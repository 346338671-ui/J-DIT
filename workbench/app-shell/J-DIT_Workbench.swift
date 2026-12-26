// J-DIT Workbench 原生壳（macOS）
// J-DIT Workbench native shell (macOS)
// ============================================================
// 为什么需要这个壳：
//   旧版 App 的可执行文件是一个 bash 脚本。脚本没有窗口、不会响应
//   macOS 的 reopen 事件：关掉浏览器窗口后，脚本和后端服务还挂在
//   Dock 里，点 Dock 图标只是激活旧进程、脚本不会重跑，于是打不开，
//   只能强制退出。
// Why this shell: the old app's executable was a bash script with no window and no reopen
// handling. Closing the browser window left script and backend in the Dock; clicking the Dock icon
// only activated the old process without re-running the script, so it never reopened and had to be
// force-quit.
//
// 这个壳只管生命周期，界面仍在浏览器里打开（保住浏览器 localStorage
// 里的项目数据、导出下载、文件夹选择等既有行为）：
//   - 启动：后端没在跑就拉起它，等 /ping 就绪后打开浏览器；
//           后端已在跑（例如旧壳留下的进程）则接管它，不重复启动。
//   - 红色关闭按钮关掉浏览器窗口：App 留在 Dock（和普通 Mac App 一样）。
//   - 点 Dock 图标 / 再次双击 App：reopen 事件重新打开浏览器页面。
//   - Cmd+Q / Dock 右键「退出」：真正退出，并停掉后端释放 8765 端口。
// The shell owns lifecycle only; UI still opens in the browser (preserving localStorage project
// data, export downloads, folder picking). Launch: start the backend if not running, wait for
// /ping, open the browser; if already running (e.g. left by an old shell), adopt it instead of
// starting another. Red close button: app stays in Dock like a normal Mac app. Dock click /
// double-click again: reopen event reopens the page. Cmd+Q / Dock Quit: truly quit and stop the
// backend, freeing port 8765.
//
// 编译：swiftc -O -o J-DIT_Workbench J-DIT_Workbench.swift
//       （由 workbench/重打包Workbench.command 自动完成）
// Build: swiftc -O -o J-DIT_Workbench J-DIT_Workbench.swift (done automatically by the repack
// .command)
import AppKit
import Foundation

let kPort = 8765
let kBaseURL = URL(string: "http://localhost:\(kPort)")!
let kPingURL = URL(string: "http://localhost:\(kPort)/ping")!

final class AppDelegate: NSObject, NSApplicationDelegate {
    private var serverProcess: Process?
    /// 接管的旧后端进程 pid（不是本壳拉起的）；退出时同样停掉，避免僵尸占端口。
    // Adopted legacy backend pid (not started by this shell); also stopped on quit so no zombie
    // holds the port.
    private var adoptedPID: pid_t?
    private var starting = false

    // MARK: - 路径
    // MARK: - Paths
    private var resourcesDir: URL {
        Bundle.main.resourceURL ?? Bundle.main.bundleURL
            .appendingPathComponent("Contents/Resources")
    }
    private var serverExecutable: URL {
        resourcesDir
            .appendingPathComponent("J-DIT_Workbench_Server")
            .appendingPathComponent("J-DIT_Workbench_Server")
    }
    private var htmlFile: URL {
        resourcesDir.appendingPathComponent("J-DIT_Workbench.html")
    }
    private var logFile: URL {
        let dir = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Logs/J-DIT Workbench")
        try? FileManager.default.createDirectory(
            at: dir, withIntermediateDirectories: true)
        return dir.appendingPathComponent("J-DIT_Workbench.log")
    }

    private func log(_ message: String) {
        let line = "[\(ISO8601DateFormatter().string(from: Date()))] \(message)\n"
        if let data = line.data(using: .utf8) {
            if let handle = try? FileHandle(forWritingTo: logFile) {
                handle.seekToEndOfFile()
                handle.write(data)
                try? handle.close()
            } else {
                try? data.write(to: logFile)
            }
        }
    }

    // MARK: - 后端探活
    /// /ping 返回 J-DIT 标识才算我们的后端在跑（兼容旧版无 app 字段）。
    // MARK: - Backend liveness. /ping must return the J-DIT marker to count as our backend (legacy
    // builds without the app field tolerated).
    private func pingOK() -> Bool {
        var request = URLRequest(url: kPingURL)
        request.timeoutInterval = 1
        request.cachePolicy = .reloadIgnoringLocalCacheData
        let semaphore = DispatchSemaphore(value: 0)
        var ok = false
        URLSession.shared.dataTask(with: request) { data, response, _ in
            defer { semaphore.signal() }
            guard let http = response as? HTTPURLResponse, http.statusCode == 200,
                  let data = data,
                  let json = try? JSONSerialization.jsonObject(with: data)
                    as? [String: Any],
                  (json["status"] as? String) == "ok" else { return }
            // 新版带 app 标识；旧版只有 version/hash_algorithm，也认。
            // New builds carry the app marker; legacy ones only version/hash_algorithm. Both
            // accepted.
            if let app = json["app"] as? String {
                ok = (app == "j-dit-workbench")
            } else {
                ok = json["version"] != nil && json["hash_algorithm"] != nil
            }
        }.resume()
        _ = semaphore.wait(timeout: .now() + 2)
        return ok
    }

    /// 找到占用 8765 的进程 pid（接管旧壳留下的后端时用）。
    // Find the pid holding port 8765 (when adopting a backend left by an old shell).
    private func pidOnPort() -> pid_t? {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/sbin/lsof")
        process.arguments = ["-nP", "-iTCP:\(kPort)", "-sTCP:LISTEN", "-t"]
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = Pipe()
        do { try process.run() } catch { return nil }
        process.waitUntilExit()
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        guard let text = String(data: data, encoding: .utf8) else { return nil }
        for line in text.split(separator: "\n") {
            if let pid = pid_t(line.trimmingCharacters(in: .whitespaces)),
               pid > 0, pid != getpid() {
                return pid
            }
        }
        return nil
    }

    // MARK: - 启动 / 重开
    // MARK: - Launch / reopen
    func applicationDidFinishLaunching(_ notification: Notification) {
        buildMenu()
        log("APP_START")
        ensureServerAndOpen()
    }

    /// 点 Dock 图标、或 App 已在运行时再次双击：重新打开页面。
    // Dock click, or double-click while already running: reopen the page.
    func applicationShouldHandleReopen(
        _ sender: NSApplication, hasVisibleWindows flag: Bool
    ) -> Bool {
        log("APP_REOPEN")
        ensureServerAndOpen()
        return true
    }

    private func ensureServerAndOpen() {
        if starting { return }
        starting = true
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            defer { DispatchQueue.main.async { self.starting = false } }

            if self.pingOK() {
                // 后端已在跑：可能是本壳拉起的，也可能是旧壳留下的。
                // Backend already running: started by this shell, or left by an old one.
                if self.serverProcess == nil, self.adoptedPID == nil {
                    self.adoptedPID = self.pidOnPort()
                    self.log("SERVER_ADOPTED pid=\(self.adoptedPID ?? -1)")
                }
                self.openBrowser()
                return
            }

            guard FileManager.default.isExecutableFile(
                atPath: self.serverExecutable.path) else {
                self.log("SERVER_NOT_FOUND \(self.serverExecutable.path)")
                self.showAlert(
                    "J-DIT Workbench 启动失败 / failed to start",
                    "找不到后端程序，请双击 workbench 文件夹里的「重打包Workbench.command」重新打包。\nBackend program not found; double-click the repack .command in the workbench folder to rebuild.")
                return
            }

            let process = Process()
            process.executableURL = self.serverExecutable
            var env = ProcessInfo.processInfo.environment
            env["J_DIT_HTML_FILE"] = self.htmlFile.path
            env["J_DIT_NO_BROWSER"] = "1"  // 浏览器由壳打开，避免开两个标签 / Browser opened by the shell, avoiding two tabs.
            process.environment = env
            if let handle = try? FileHandle(forWritingTo: self.logFile) {
                handle.seekToEndOfFile()
                process.standardOutput = handle
                process.standardError = handle
            }
            do {
                try process.run()
            } catch {
                self.log("SERVER_LAUNCH_FAILED \(error)")
                self.showAlert("J-DIT Workbench 启动失败 / failed to start",
                               "后端程序无法启动。日志位置：\(self.logFile.path)\nBackend program could not start. Log: \(self.logFile.path)")
                return
            }
            self.serverProcess = process
            self.log("SERVER_PID=\(process.processIdentifier)")

            // 等后端就绪（最多约 10 秒）
            // Wait for the backend (about 10s max).
            for _ in 0..<100 {
                if self.pingOK() {
                    self.log("SERVER_READY")
                    self.openBrowser()
                    return
                }
                if !process.isRunning { break }
                Thread.sleep(forTimeInterval: 0.1)
            }
            self.log("SERVER_FAILED")
            if process.isRunning { process.terminate() }
            self.serverProcess = nil
            self.showAlert("J-DIT Workbench 启动失败 / failed to start",
                           "后端服务未能正常启动。日志位置：\(self.logFile.path)\nBackend service did not start properly. Log: \(self.logFile.path)")
        }
    }

    private func openBrowser() {
        DispatchQueue.main.async {
            NSWorkspace.shared.open(kBaseURL)
        }
    }

    private func showAlert(_ title: String, _ message: String) {
        DispatchQueue.main.async {
            NSApp.activate(ignoringOtherApps: true)
            let alert = NSAlert()
            alert.messageText = title
            alert.informativeText = message
            alert.alertStyle = .warning
            alert.addButton(withTitle: "好 / OK")
            alert.runModal()
        }
    }

    // MARK: - 退出：停后端、释放端口
    // MARK: - Quit: stop backend, free the port
    func applicationShouldTerminate(
        _ sender: NSApplication
    ) -> NSApplication.TerminateReply {
        log("APP_QUIT")
        stopServer()
        return .terminateNow
    }

    private func stopServer() {
        if let process = serverProcess, process.isRunning {
            process.terminate()  // SIGTERM，后端随即退出释放端口 / SIGTERM; backend exits and frees the port.
            let deadline = Date().addingTimeInterval(3)
            while process.isRunning && Date() < deadline {
                Thread.sleep(forTimeInterval: 0.05)
            }
            if process.isRunning {
                kill(process.processIdentifier, SIGKILL)
            }
        }
        serverProcess = nil

        if let pid = adoptedPID {
            kill(pid, SIGTERM)
            let deadline = Date().addingTimeInterval(3)
            while kill(pid, 0) == 0 && Date() < deadline {
                Thread.sleep(forTimeInterval: 0.05)
            }
            if kill(pid, 0) == 0 {
                kill(pid, SIGKILL)
            }
        }
        adoptedPID = nil
        log("SERVER_STOPPED")
    }

    // MARK: - 菜单（Cmd+Q 等标准行为）
    // MARK: - Menu (standard behavior incl. Cmd+Q)
    private func buildMenu() {
        let mainMenu = NSMenu()

        let appItem = NSMenuItem()
        mainMenu.addItem(appItem)
        let appMenu = NSMenu()
        appItem.submenu = appMenu
        appMenu.addItem(withTitle: "关于 / About J-DIT Workbench",
                        action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)),
                        keyEquivalent: "")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "隐藏 / Hide J-DIT Workbench",
                        action: #selector(NSApplication.hide(_:)),
                        keyEquivalent: "h")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "退出 / Quit J-DIT Workbench",
                        action: #selector(NSApplication.terminate(_:)),
                        keyEquivalent: "q")

        NSApp.mainMenu = mainMenu
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
