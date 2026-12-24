import os
import threading
import tkinter as tk
from tkinter import ttk, messagebox

try:
    from AppKit import NSOpenPanel
    HAS_APPKIT = True
except ImportError:
    HAS_APPKIT = False

# ================= 全局变量 =================
files = []
base_dir = ""
_undo_stack = []

root = None
preview_tree = None
status_var = None

# --- 变量稍后在 root 之后创建 ---

def push_undo(pairs):
    _undo_stack.append(pairs)
    if len(_undo_stack) > 50:
        _undo_stack.pop(0)

def do_undo():
    if not _undo_stack:
        messagebox.showinfo("提示", "没有可撤销的操作")
        return
    pairs = _undo_stack.pop()
    success_count = 0
    for old_path, new_path in reversed(pairs):
        if os.path.exists(new_path):
            try:
                os.rename(new_path, old_path)
                success_count += 1
            except Exception as e:
                messagebox.showerror("恢复失败", f"{os.path.basename(new_path)}\n{str(e)}")
                return
    messagebox.showinfo("撤销完成", f"已成功恢复 {success_count} 个文件")
    _load_files_async()

def _generate_new_name(filename, counter, **kwargs):
    name, ext = os.path.splitext(filename)
    v = kwargs

    if v['prefix_var'].get().strip():
        p = v['prefix_var'].get().strip()
        if v['count_prefix_var'].get(): p = p.replace("{n}", str(counter))
        name = p + name
    if v['suffix_var'].get().strip():
        s = v['suffix_var'].get().strip()
        if v['count_suffix_var'].get(): s = s.replace("{n}", str(counter))
        name = name + s
    if v['insert_txt_var'].get().strip():
        it = v['insert_txt_var'].get().strip()
        if v['count_insert_var'].get(): it = it.replace("{n}", str(counter))
        target_txt = v['insert_target_var'].get().strip()
        if target_txt and target_txt in name:
            idx = name.find(target_txt)
            if v['insert_pos_option_var'].get() == "之前":
                name = name[:idx] + it + name[idx:]
            else:
                name = name[:idx + len(target_txt)] + it + name[idx + len(target_txt):]
    if v['rep_old_var'].get().strip():
        ro = v['rep_old_var'].get().strip()
        rn = v['rep_new_var'].get().strip()
        if v['count_rep_var'].get(): rn = rn.replace("{n}", str(counter))
        name = name.replace(ro, rn)
    if v['pos_txt_var'].get().strip() and v['pos_start_var'].get().strip() and v['pos_end_var'].get().strip():
        try:
            ps = int(v['pos_start_var'].get().strip()) - 1
            pe = int(v['pos_end_var'].get().strip())
            pt = v['pos_txt_var'].get().strip()
            if v['count_pos_var'].get(): pt = pt.replace("{n}", str(counter))
            if pe > ps: name = name[:ps] + pt + name[pe:]
            else: name = name[:ps] + pt + name[ps:]
        except ValueError:
            pass
    return name + ext

def do_rename():
    global files
    if not files:
        messagebox.showwarning("提示", "请先导入文件或文件夹")
        return
    pairs = []
    counter = int(v['count_start_var'].get().strip() or "1")
    for filename in files:
        new_filename = _generate_new_name(filename, counter, **v)
        if new_filename != filename:
            old_path = os.path.join(base_dir, filename)
            new_path = os.path.join(base_dir, new_filename)
            if os.path.exists(new_path):
                messagebox.showerror("错误", f"文件已存在，无法重命名：\n{new_filename}")
                return
            os.rename(old_path, new_path)
            pairs.append((old_path, new_path))
        counter += 1
    if pairs:
        push_undo(pairs)
        _load_files_async()
        messagebox.showinfo("完成", f"已成功重命名 {len(pairs)} 个文件")
    else:
        messagebox.showinfo("提示", "文件名未发生变化")

def _load_files_async():
    if not base_dir or not os.path.isdir(base_dir):
        return
    global files
    new_files = sorted([f for f in os.listdir(base_dir) if os.path.isfile(os.path.join(base_dir, f))])
    root.after(0, _apply_files_to_preview, new_files, False)

def _on_any_input_change(*args):
    _do_refresh_preview()

def _do_refresh_preview():
    root.after(0, _apply_files_to_preview, files, True)

def _apply_files_to_preview(new_files, is_update):
    if not is_update:
        files.clear()
        files.extend(new_files)
        status_var.set(f"已导入 {len(files)} 个文件" if files else "未导入任何文件")

    preview_tree.delete(*preview_tree.get_children())
    if not files:
        return

    counter = int(v['count_start_var'].get().strip() or "1")
    max_display = 300
    generated_names = []

    for filename in files[:max_display]:
        new_filename = _generate_new_name(filename, counter, **v)
        generated_names.append((filename, new_filename))
        counter += 1

    has_conflict = False
    for old_name, new_name in generated_names:
        tags = []
        if new_name != old_name:
            if any(o == new_name and o != old_name for o, _ in generated_names):
                tags.append("conflict")
                has_conflict = True
        preview_tree.insert("", "end", values=(old_name, new_name), tags=tags)

    if has_conflict:
        status_var.set("已导入 " + str(len(files)) + " 个文件 | 🔴 存在命名冲突")
    elif files:
        status_var.set(f"已导入 {len(files)} 个文件")

def import_target():
    def run():
        paths = []
        if HAS_APPKIT:
            panel = NSOpenPanel.openPanel()
            panel.setCanChooseFiles_(True)
            panel.setCanChooseDirectories_(True)
            panel.setAllowsMultipleSelection_(True)
            panel.setResolvesAliases_(False)
            if panel.runModal() == 1:
                paths = [str(u.path()) for u in panel.URLs()]
        else:
            import tkinter.filedialog as fd
            paths = list(fd.askopenfilenames(title="选择文件"))
        if not paths:
            return

        new_files = []
        global base_dir
        selected_dirs = [p for p in paths if os.path.isdir(p)]
        selected_files = [p for p in paths if os.path.isfile(p)]

        if selected_dirs:
            base_dir = selected_dirs[0]
            for f in sorted(os.listdir(base_dir)):
                fp = os.path.join(base_dir, f)
                if os.path.isfile(fp):
                    new_files.append(f)
        if selected_files:
            for fp in selected_files:
                new_files.append(os.path.basename(fp))
                if not base_dir:
                    base_dir = os.path.dirname(fp)

        root.after(0, _apply_files_to_preview, new_files, False)

    t = threading.Thread(target=run)
    t.daemon = True
    t.start()

def clear_files():
    global files, base_dir
    files = []
    base_dir = ""
    status_var.set("")
    _do_refresh_preview()

def on_count_toggle():
    state = "normal" if v['enable_count_var'].get() else "disabled"
    for cb in count_checkboxes:
        cb.config(state=state)
    try:
        _do_refresh_preview()
    except Exception:
        pass

# ========== 主程序入口 ==========
root = tk.Tk()
root.title("批量重命名工具")
root.geometry("720x620")
root.bind('<Command-h>', lambda e: root.iconify())
root.bind('<Command-q>', lambda e: root.quit())
root.bind('<Command-z>', lambda e: do_undo())
root.bind('<Command-m>', lambda e: root.iconify())

# --- 所有变量在 root 之后创建 ---
prefix_var = tk.StringVar()
suffix_var = tk.StringVar()
insert_txt_var = tk.StringVar()
insert_target_var = tk.StringVar()
insert_pos_option_var = tk.StringVar(value="之前")
rep_old_var = tk.StringVar()
rep_new_var = tk.StringVar()
pos_start_var = tk.StringVar(value="1")
pos_end_var = tk.StringVar(value="1")
pos_txt_var = tk.StringVar()
count_start_var = tk.StringVar(value="1")

enable_count_var = tk.BooleanVar()
count_prefix_var = tk.BooleanVar()
count_suffix_var = tk.BooleanVar()
count_insert_var = tk.BooleanVar()
count_rep_var = tk.BooleanVar()
count_pos_var = tk.BooleanVar()

v = {
    'prefix_var': prefix_var, 'suffix_var': suffix_var,
    'insert_txt_var': insert_txt_var, 'insert_target_var': insert_target_var,
    'insert_pos_option_var': insert_pos_option_var,
    'rep_old_var': rep_old_var, 'rep_new_var': rep_new_var,
    'pos_start_var': pos_start_var, 'pos_end_var': pos_end_var,
    'pos_txt_var': pos_txt_var, 'count_start_var': count_start_var,
    'enable_count_var': enable_count_var,
    'count_prefix_var': count_prefix_var, 'count_suffix_var': count_suffix_var,
    'count_insert_var': count_insert_var, 'count_rep_var': count_rep_var,
    'count_pos_var': count_pos_var,
}

trace_vars = list(v.values())
for var in trace_vars:
    var.trace_add("write", _on_any_input_change)

status_var = tk.StringVar(value="")
count_checkboxes = []

# --- 顶部导入区 ---
top_frame = ttk.Frame(root, padding=8)
top_frame.pack(fill="x")
ttk.Button(top_frame, text="导入文件 / 文件夹", command=import_target, width=22).pack(side="left", padx=2)
ttk.Button(top_frame, text="清空", command=clear_files, width=10).pack(side="left", padx=5)
ttk.Label(top_frame, textvariable=status_var, foreground="#666").pack(side="left", padx=(8, 0))

# --- 规则控制面板 ---
ttk.Label(root, text="重命名规则", font=("SF Pro Text", 14, "bold")).pack(anchor="w", padx=12, pady=(8, 0))
rule_frame = ttk.Frame(root)
rule_frame.pack(fill="x", padx=10, pady=5)

count_container = ttk.Frame(rule_frame)
count_container.grid(row=0, column=0, columnspan=2, sticky="w", pady=3, padx=5)
ttk.Checkbutton(count_container, text="启用计数", variable=enable_count_var, command=on_count_toggle).pack(side="left")
ttk.Label(count_container, text="起始数字：").pack(side="left", padx=(8, 2))
ttk.Entry(count_container, textvariable=count_start_var, width=4).pack(side="left", padx=(0, 12))

def _count_cb(parent, var, row):
    cb = ttk.Checkbutton(parent, text="应用计数", variable=var, command=_do_refresh_preview)
    cb.grid(row=row, column=3, padx=(8, 0))
    count_checkboxes.append(cb)
    return cb

ttk.Label(rule_frame, text="前缀：").grid(row=1, column=0, sticky="w", pady=4, padx=5)
ttk.Entry(rule_frame, textvariable=prefix_var, width=25).grid(row=1, column=1, sticky="w")
_count_cb(rule_frame, count_prefix_var, 1)

ttk.Label(rule_frame, text="后缀：").grid(row=2, column=0, sticky="w", pady=4, padx=5)
ttk.Entry(rule_frame, textvariable=suffix_var, width=25).grid(row=2, column=1, sticky="w")
_count_cb(rule_frame, count_suffix_var, 2)

ttk.Label(rule_frame, text="插入文字：").grid(row=3, column=0, sticky="w", pady=4, padx=5)
frame_insert = ttk.Frame(rule_frame)
frame_insert.grid(row=3, column=1, sticky="w")
ttk.Entry(frame_insert, textvariable=insert_txt_var, width=10).pack(side="left")
ttk.Label(frame_insert, text="在").pack(side="left", padx=(6, 2))
ttk.Entry(frame_insert, textvariable=insert_target_var, width=10).pack(side="left")
ttk.OptionMenu(frame_insert, insert_pos_option_var, "之前", "之前", "之后").pack(side="left", padx=(6, 2))
_count_cb(rule_frame, count_insert_var, 3)

ttk.Label(rule_frame, text="替换文字：").grid(row=4, column=0, sticky="w", pady=4, padx=5)
frame_rep = ttk.Frame(rule_frame)
frame_rep.grid(row=4, column=1, sticky="w")
ttk.Entry(frame_rep, textvariable=rep_old_var, width=10).pack(side="left")
ttk.Label(frame_rep, text=" 为 ").pack(side="left")
ttk.Entry(frame_rep, textvariable=rep_new_var, width=10).pack(side="left")
_count_cb(rule_frame, count_rep_var, 4)

ttk.Label(rule_frame, text="位置替换：").grid(row=5, column=0, sticky="w", pady=4, padx=5)
frame_pos = ttk.Frame(rule_frame)
frame_pos.grid(row=5, column=1, sticky="w")
ttk.Label(frame_pos, text="从第").pack(side="left")
ttk.Entry(frame_pos, textvariable=pos_start_var, width=3).pack(side="left", padx=2)
ttk.Label(frame_pos, text="位到第").pack(side="left")
ttk.Entry(frame_pos, textvariable=pos_end_var, width=3).pack(side="left", padx=2)
ttk.Label(frame_pos, text="位，替换为").pack(side="left", padx=(4, 2))
ttk.Entry(frame_pos, textvariable=pos_txt_var, width=8).pack(side="left")
_count_cb(rule_frame, count_pos_var, 5)

on_count_toggle()

# --- 实时预览区 ---
ttk.Label(root, text="实时预览：").pack(anchor="w", padx=12, pady=(10, 0))

preview_tree = ttk.Treeview(root, columns=("原文件名", "新文件名"), show="headings", height=8)
preview_tree.heading("原文件名", text="原文件名")
preview_tree.heading("新文件名", text="新文件名")
preview_tree.column("原文件名", width=325)
preview_tree.column("新文件名", width=325)
preview_tree.pack(fill="both", expand=True, padx=12, pady=2)

sb = ttk.Scrollbar(root, orient="vertical", command=preview_tree.yview)
sb.pack(side="right", fill="y", padx=(0, 12))
preview_tree.configure(yscrollcommand=sb.set)

preview_tree.tag_configure("conflict", foreground="#ff3b30")

# --- 修复分割线：绑定在表格上并跟随第一列宽度 ---
root.canvas_divider = tk.Canvas(preview_tree, width=1, bg='#e0e0e0', bd=0, highlightthickness=0)
root.canvas_divider.place(x=0, y=0, width=1, relheight=1.0)

# 动态获取并更新分割线位置
def _update_divider_position(event=None):
    # 获取第一列（原文件名）的实时宽度
    col_width = preview_tree.column("原文件名", "width")
    # 重新定位分割线
    root.canvas_divider.place(x=col_width, y=0, width=1, relheight=1.0)

# 绑定表格的 `<Configure>` 事件，当表格大小变化时自动重算分割线位置
preview_tree.bind("<Configure>", _update_divider_position)
# 立即执行一次初始化
root.update_idletasks()
_update_divider_position()

# --- 底部按钮 ---
btn_frame = ttk.Frame(root, padding=10)
btn_frame.pack(fill="x")
ttk.Button(btn_frame, text="执行重命名", command=do_rename, width=15).pack(side="left", padx=5)
ttk.Button(btn_frame, text="撤销上一步 (⌘Z)", command=do_undo, width=15).pack(side="left", padx=5)

root.mainloop()
