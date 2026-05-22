"""
PST Viewer — Mac için PST e-posta görüntüleyici
Gereksinim: brew install libpst
Kullanım  : /opt/homebrew/bin/python3.11 pst_viewer.py
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText
import subprocess, tempfile, shutil, os, mailbox, email, email.header, threading, re, html as html_lib

READPST = shutil.which("readpst") or "/opt/homebrew/bin/readpst"


def decode_header(value):
    if not value:
        return ""
    parts = email.header.decode_header(value)
    result = []
    for fragment, enc in parts:
        if isinstance(fragment, bytes):
            result.append(fragment.decode(enc or "utf-8", errors="replace"))
        else:
            result.append(str(fragment))
    return " ".join(result)


def get_body_and_attachments(msg):
    plain, html_text = None, None
    attachments = []
    for part in msg.walk():
        ct   = part.get_content_type()
        disp = str(part.get("Content-Disposition") or "")
        name = part.get_filename()
        if "attachment" in disp or name:
            attachments.append(part)
            continue
        if ct == "text/plain" and plain is None:
            plain = _decode_part(part)
        elif ct == "text/html" and html_text is None:
            html_text = _decode_part(part)
    if plain and plain.strip():
        body = plain.strip()
    elif html_text:
        body = _strip_html(html_text)
    else:
        raw = msg.get_payload()
        body = raw.strip() if isinstance(raw, str) and raw.strip() else "(İçerik bulunamadı)"
    return body, attachments


def _decode_part(part):
    payload = part.get_payload(decode=True)
    if not payload:
        return ""
    charset = part.get_content_charset() or "utf-8"
    for enc in (charset, "utf-8", "latin-1", "cp1252", "iso-8859-9"):
        try:
            return payload.decode(enc)
        except (UnicodeDecodeError, LookupError):
            pass
    return payload.decode("utf-8", errors="replace")


def _strip_html(html_text):
    text = re.sub(r"<(style|script|head)[^>]*>.*?</(style|script|head)>",
                  "", html_text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<br[^>]*>",  "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</p>",        "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<p[^>]*>",   "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</div>",      "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</tr>",       "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</td>",       " ",  text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>",    "",   text)
    text = html_lib.unescape(text)
    lines = [ln.rstrip() for ln in text.splitlines()]
    result, prev_empty = [], False
    for ln in lines:
        if ln == "":
            if not prev_empty:
                result.append("")
            prev_empty = True
        else:
            result.append(ln)
            prev_empty = False
    return "\n".join(result).strip()


def safe_filename(name, used):
    """Çakışmayan güvenli dosya adı üret."""
    name = re.sub(r'[\\/:*?"<>|]', "_", name).strip() or "ek_dosya"
    base, ext = os.path.splitext(name)
    candidate = name
    counter = 1
    while candidate in used:
        candidate = "%s_%d%s" % (base, counter, ext)
        counter += 1
    used.add(candidate)
    return candidate


class PSTViewer:
    def __init__(self, root):
        self.root = root
        self.root.title("PST Viewer")
        self.root.geometry("1350x840")
        self.root.minsize(900, 560)

        self._tmpdir = None
        self._folder_map  = {}   # node -> mbox path
        self._mbox_paths  = []   # tüm mbox dosyalarının listesi (global arama için)
        self._messages    = []
        self._all_items   = []
        self._current_attachments = []

        # Global arama sonuçları
        self._gsearch_results = []  # [(mbox_path, msg_idx, msg)]
        self._gsearch_ptr = -1

        self._build_menu()
        self._build_ui()
        self._status("Başlamak için  Dosya › PST Dosyası Aç  kullanın.")

    def _build_menu(self):
        bar = tk.Menu(self.root)
        fm  = tk.Menu(bar, tearoff=False)
        fm.add_command(label="PST Dosyası Aç…", command=self.open_pst)
        fm.add_separator()
        fm.add_command(label="Çıkış", command=self._quit)
        bar.add_cascade(label="Dosya", menu=fm)
        self.root.config(menu=bar)
        self.root.bind_all("<Command-o>", lambda e: self.open_pst())
        self.root.bind_all("<Command-q>", lambda e: self._quit())

    def _quit(self):
        self._cleanup()
        self.root.quit()

    def _build_ui(self):
        # ── Üst toolbar ──────────────────────────────────────────────────
        tb = ttk.Frame(self.root)
        tb.pack(side=tk.TOP, fill=tk.X, padx=8, pady=(8, 0))

        ttk.Button(tb, text="📂 PST Aç", command=self.open_pst).pack(side=tk.LEFT, padx=(0,6))
        ttk.Separator(tb, orient="vertical").pack(side=tk.LEFT, fill=tk.Y, padx=4)

        # Global arama
        ttk.Label(tb, text="🔍 Tüm Maillerde Ara:").pack(side=tk.LEFT)
        self._gsv = tk.StringVar()
        self._g_entry = ttk.Entry(tb, textvariable=self._gsv, width=28)
        self._g_entry.pack(side=tk.LEFT, padx=4)
        self._g_entry.bind("<Return>", lambda e: self._global_search())
        ttk.Button(tb, text="Ara",   command=self._global_search).pack(side=tk.LEFT)
        ttk.Button(tb, text="▼ İleri", command=lambda: self._gsearch_navigate(1)).pack(side=tk.LEFT, padx=2)
        ttk.Button(tb, text="▲ Geri",  command=lambda: self._gsearch_navigate(-1)).pack(side=tk.LEFT)
        self._g_lbl = ttk.Label(tb, text="", foreground="#555", width=18)
        self._g_lbl.pack(side=tk.LEFT, padx=6)

        ttk.Separator(tb, orient="vertical").pack(side=tk.LEFT, fill=tk.Y, padx=6)

        # Tüm ekleri indir
        ttk.Button(tb, text="📥 Tüm Ekleri İndir", command=self._download_all_attachments,
                   style="Accent.TButton").pack(side=tk.LEFT)
        self._dl_lbl = ttk.Label(tb, text="", foreground="#555")
        self._dl_lbl.pack(side=tk.LEFT, padx=6)

        # Progress bar
        self._prog_frame = ttk.Frame(self.root)
        self._prog_lbl = ttk.Label(self._prog_frame, text="")
        self._prog_lbl.pack(side=tk.LEFT, padx=6)
        self._prog = ttk.Progressbar(self._prog_frame, mode="indeterminate")
        self._prog.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)

        # ── Üç panel ─────────────────────────────────────────────────────
        paned = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        # Panel 1 – Klasörler
        lf1 = ttk.LabelFrame(paned, text="Klasörler", padding=4)
        paned.add(lf1, weight=1)
        self._ftree = ttk.Treeview(lf1, show="tree", selectmode="browse")
        sb1 = ttk.Scrollbar(lf1, orient="vertical", command=self._ftree.yview)
        self._ftree.configure(yscrollcommand=sb1.set)
        sb1.pack(side=tk.RIGHT, fill=tk.Y)
        self._ftree.pack(fill=tk.BOTH, expand=True)
        self._ftree.bind("<<TreeviewSelect>>", self._on_folder)

        # Panel 2 – E-posta listesi
        lf2 = ttk.LabelFrame(paned, text="E-postalar", padding=4)
        paned.add(lf2, weight=2)

        # Klasör içi filtre
        ff = ttk.Frame(lf2)
        ff.pack(fill=tk.X, pady=(0,4))
        ttk.Label(ff, text="Filtrele:").pack(side=tk.LEFT)
        self._sv = tk.StringVar()
        self._sv.trace("w", self._on_filter)
        ttk.Entry(ff, textvariable=self._sv, width=24).pack(side=tk.LEFT, padx=4)

        cols = ("sender", "subject", "date")
        self._mlist = ttk.Treeview(lf2, columns=cols, show="headings", selectmode="browse")
        self._mlist.heading("sender",  text="Gönderen")
        self._mlist.heading("subject", text="Konu")
        self._mlist.heading("date",    text="Tarih")
        self._mlist.column("sender",  width=175, stretch=False)
        self._mlist.column("subject", width=250)
        self._mlist.column("date",    width=150, stretch=False)
        sb2 = ttk.Scrollbar(lf2, orient="vertical", command=self._mlist.yview)
        self._mlist.configure(yscrollcommand=sb2.set)
        sb2.pack(side=tk.RIGHT, fill=tk.Y)
        self._mlist.pack(fill=tk.BOTH, expand=True)
        self._mlist.bind("<<TreeviewSelect>>", self._on_mail)

        # Panel 3 – İçerik
        lf3 = ttk.LabelFrame(paned, text="İçerik", padding=4)
        paned.add(lf3, weight=3)

        hdr = ttk.Frame(lf3)
        hdr.pack(fill=tk.X, pady=(0,2))
        self._l_subj = ttk.Label(hdr, text="", font=("", 12, "bold"),
                                  wraplength=500, anchor="w", foreground="#111")
        self._l_from = ttk.Label(hdr, text="", foreground="#444", anchor="w")
        self._l_to   = ttk.Label(hdr, text="", foreground="#444", anchor="w")
        self._l_date = ttk.Label(hdr, text="", foreground="#444", anchor="w")
        for lbl in (self._l_subj, self._l_from, self._l_to, self._l_date):
            lbl.pack(fill=tk.X)

        # Ek dosyalar
        self._att_frame = ttk.Frame(lf3)
        ttk.Label(self._att_frame, text="📎 Ekler:", foreground="#555").pack(side=tk.LEFT)
        self._att_list = ttk.Combobox(self._att_frame, state="readonly", width=35)
        self._att_list.pack(side=tk.LEFT, padx=4)
        ttk.Button(self._att_frame, text="💾 Kaydet", command=self._save_attachment).pack(side=tk.LEFT)

        ttk.Separator(lf3, orient="horizontal").pack(fill=tk.X, pady=4)

        # İçerik araması (aktif mail içinde)
        sb = ttk.Frame(lf3)
        sb.pack(fill=tk.X, pady=(0,4))
        ttk.Label(sb, text="Mail İçinde Ara:").pack(side=tk.LEFT)
        self._csv = tk.StringVar()
        self._c_entry = ttk.Entry(sb, textvariable=self._csv, width=24)
        self._c_entry.pack(side=tk.LEFT, padx=4)
        self._c_entry.bind("<Return>", lambda e: self._search_in_body())
        ttk.Button(sb, text="Bul ▼", command=self._search_in_body).pack(side=tk.LEFT)
        ttk.Button(sb, text="▲",     command=lambda: self._search_in_body(backward=True)).pack(side=tk.LEFT, padx=2)
        ttk.Button(sb, text="Temizle", command=self._clear_body_search).pack(side=tk.LEFT, padx=4)
        self._c_lbl = ttk.Label(sb, text="", foreground="#666")
        self._c_lbl.pack(side=tk.LEFT)

        self._body = ScrolledText(lf3, wrap=tk.WORD, state=tk.DISABLED,
                                  font=("Helvetica", 11),
                                  foreground="#111111", background="#ffffff",
                                  insertbackground="#111111", relief=tk.FLAT)
        self._body.pack(fill=tk.BOTH, expand=True)
        self._body.tag_configure("highlight",  background="#FFD700", foreground="#000")
        self._body.tag_configure("highlight_g", background="#FF8C00", foreground="#fff")

        self._svar = tk.StringVar()
        ttk.Label(self.root, textvariable=self._svar,
                  relief=tk.SUNKEN, anchor="w", padding=(8,2)).pack(side=tk.BOTTOM, fill=tk.X)

    # ── PST aç ──────────────────────────────────────────────────────────
    def open_pst(self):
        path = filedialog.askopenfilename(
            title="PST Dosyası Seç",
            filetypes=[("Outlook Veri Dosyası", "*.pst *.ost"), ("Tüm Dosyalar", "*.*")]
        )
        if not path:
            return
        self._cleanup()
        self._tmpdir = tempfile.mkdtemp(prefix="pst_viewer_")
        self._show_progress(True, "PST dönüştürülüyor…")
        threading.Thread(target=self._convert, args=(path,), daemon=True).start()

    def _convert(self, path):
        try:
            result = subprocess.run(
                [READPST, "-r", "-o", self._tmpdir, path],
                capture_output=True, text=True
            )
            if result.returncode != 0 and not os.listdir(self._tmpdir):
                raise RuntimeError(result.stderr or "readpst başarısız oldu.")
            self.root.after(0, self._load_tree, path)
        except Exception as exc:
            err = str(exc)
            self.root.after(0, lambda: (self._show_progress(False),
                                        messagebox.showerror("Hata", err)))

    def _load_tree(self, path):
        self._show_progress(False)
        self._ftree.delete(*self._ftree.get_children())
        self._mlist.delete(*self._mlist.get_children())
        self._messages.clear()
        self._mbox_paths.clear()
        self._clear_preview()
        self._folder_map.clear()
        self._walk_dir(self._tmpdir, "")
        self._status("Açık: " + os.path.basename(path) +
                     "   |   " + str(len(self._mbox_paths)) + " klasör")

    def _walk_dir(self, dirpath, parent_node):
        try:
            entries = sorted(os.scandir(dirpath), key=lambda e: e.name.lower())
        except Exception:
            return
        for entry in entries:
            if entry.is_dir():
                node = self._ftree.insert(parent_node, "end", text="📁 " + entry.name)
                mbox_inner = os.path.join(entry.path, "mbox")
                if os.path.isfile(mbox_inner):
                    self._folder_map[node] = mbox_inner
                    self._mbox_paths.append(mbox_inner)
                mbox_sibling = os.path.join(dirpath, entry.name + ".mbox")
                if os.path.isfile(mbox_sibling):
                    self._folder_map[node] = mbox_sibling
                    self._mbox_paths.append(mbox_sibling)
                self._walk_dir(entry.path, node)
            elif entry.name.endswith(".mbox"):
                folder_name = entry.name[:-5]
                node = self._ftree.insert(parent_node, "end", text="📁 " + folder_name)
                self._folder_map[node] = entry.path
                self._mbox_paths.append(entry.path)

    # ── Klasör ──────────────────────────────────────────────────────────
    def _on_folder(self, event=None):
        sel = self._ftree.selection()
        if not sel:
            return
        mp = self._folder_map.get(sel[0])
        if mp:
            self._load_messages(mp)

    def _load_messages(self, mbox_path):
        self._mlist.delete(*self._mlist.get_children())
        self._messages.clear()
        self._all_items.clear()
        self._clear_preview()
        try:
            mb   = mailbox.mbox(mbox_path)
            msgs = list(mb.values())
        except Exception as exc:
            self._status("Hata: " + str(exc))
            return
        for msg in msgs:
            sender  = decode_header(msg.get("From",    "—"))
            subject = decode_header(msg.get("Subject", "(Konu yok)"))
            date    = msg.get("Date", "")[:32]
            idx     = len(self._messages)
            self._messages.append(msg)
            iid = self._mlist.insert("", "end", values=(sender, subject, date), tags=(str(idx),))
            self._all_items.append(iid)
        self._sv.set("")
        self._status(str(len(msgs)) + " e-posta yüklendi")

    # ── Klasör içi filtre ────────────────────────────────────────────────
    def _on_filter(self, *args):
        q = self._sv.get().lower().strip()
        for iid in self._all_items:
            self._mlist.detach(iid)
        for iid in self._all_items:
            vals = self._mlist.item(iid, "values")
            if not q or any(q in str(v).lower() for v in vals):
                self._mlist.reattach(iid, "", "end")

    # ── Mail seç ────────────────────────────────────────────────────────
    def _on_mail(self, event=None):
        sel = self._mlist.selection()
        if not sel:
            return
        tags = self._mlist.item(sel[0], "tags")
        if not tags:
            return
        idx = int(tags[0])
        if idx >= len(self._messages):
            return
        self._show_message(self._messages[idx])

    def _show_message(self, msg):
        self._l_subj.config(text=decode_header(msg.get("Subject", "(Konu yok)")))
        self._l_from.config(text="Gönderen:  " + decode_header(msg.get("From", "")))
        self._l_to.config(  text="Alıcı:       " + decode_header(msg.get("To",   "")))
        self._l_date.config(text="Tarih:        " + msg.get("Date", ""))

        body, attachments = get_body_and_attachments(msg)
        self._current_attachments = attachments

        if attachments:
            names = [decode_header(a.get_filename() or "ek_dosya") for a in attachments]
            self._att_list["values"] = names
            self._att_list.current(0)
            self._att_frame.pack(fill=tk.X, pady=(0,4))
        else:
            self._att_frame.pack_forget()

        self._body.config(state=tk.NORMAL)
        self._body.delete("1.0", tk.END)
        self._body.insert(tk.END, body)
        self._body.config(state=tk.DISABLED)
        self._clear_body_search()

    # ── Ek kaydet ────────────────────────────────────────────────────────
    def _save_attachment(self):
        idx = self._att_list.current()
        if idx < 0 or idx >= len(self._current_attachments):
            return
        att  = self._current_attachments[idx]
        name = decode_header(att.get_filename() or "ek_dosya")
        dest = filedialog.asksaveasfilename(initialfile=name, title="Eki Kaydet")
        if not dest:
            return
        data = att.get_payload(decode=True)
        if data:
            with open(dest, "wb") as f:
                f.write(data)
            self._status("Kaydedildi: " + dest)

    # ── TÜM EKLERİ İNDİR ────────────────────────────────────────────────
    def _download_all_attachments(self):
        if not self._mbox_paths:
            messagebox.showinfo("Bilgi", "Önce bir PST dosyası açın.")
            return
        dest_dir = filedialog.askdirectory(title="Eklerin Kaydedileceği Klasörü Seç")
        if not dest_dir:
            return
        self._show_progress(True, "Ekler taranıyor…")
        threading.Thread(target=self._do_download_all, args=(dest_dir,), daemon=True).start()

    def _do_download_all(self, dest_dir):
        total_att = 0
        total_mail = 0
        used_names = set()

        for mbox_path in self._mbox_paths:
            try:
                mb = mailbox.mbox(mbox_path)
            except Exception:
                continue
            for msg in mb.values():
                total_mail += 1
                _, attachments = get_body_and_attachments(msg)
                for att in attachments:
                    data = att.get_payload(decode=True)
                    if not data:
                        continue
                    raw_name = decode_header(att.get_filename() or "ek_dosya")
                    fname = safe_filename(raw_name, used_names)
                    dest  = os.path.join(dest_dir, fname)
                    try:
                        with open(dest, "wb") as f:
                            f.write(data)
                        total_att += 1
                    except Exception:
                        pass

        msg_txt = "%d mailde %d ek bulundu ve kaydedildi." % (total_mail, total_att)
        self.root.after(0, lambda: (
            self._show_progress(False),
            self._dl_lbl.config(text="%d ek indirildi ✓" % total_att),
            messagebox.showinfo("Tamamlandı", msg_txt)
        ))

    # ── GLOBAL ARAMA ────────────────────────────────────────────────────
    def _global_search(self):
        query = self._gsv.get().strip()
        if not query:
            return
        if not self._mbox_paths:
            messagebox.showinfo("Bilgi", "Önce bir PST dosyası açın.")
            return
        self._g_lbl.config(text="Aranıyor…")
        self._gsearch_results.clear()
        self._gsearch_ptr = -1
        threading.Thread(target=self._do_global_search, args=(query,), daemon=True).start()

    def _do_global_search(self, query):
        results = []
        pattern = re.compile(re.escape(query), re.IGNORECASE)
        for mbox_path in self._mbox_paths:
            try:
                mb = mailbox.mbox(mbox_path)
                msgs = list(mb.values())
            except Exception:
                continue
            for idx, msg in enumerate(msgs):
                subject = decode_header(msg.get("Subject", ""))
                sender  = decode_header(msg.get("From", ""))
                body, _ = get_body_and_attachments(msg)
                haystack = subject + " " + sender + " " + body
                if pattern.search(haystack):
                    results.append((mbox_path, idx, msg))

        self._gsearch_results = results
        self._gsearch_ptr = -1
        self.root.after(0, lambda: self._gsearch_done(query))

    def _gsearch_done(self, query):
        n = len(self._gsearch_results)
        if n == 0:
            self._g_lbl.config(text="Bulunamadı")
        else:
            self._g_lbl.config(text="%d sonuç" % n)
            self._gsearch_navigate(1)  # ilk sonuca git

    def _gsearch_navigate(self, direction):
        if not self._gsearch_results:
            return
        self._gsearch_ptr = (self._gsearch_ptr + direction) % len(self._gsearch_results)
        _, idx, msg = self._gsearch_results[self._gsearch_ptr]
        n = len(self._gsearch_results)
        self._g_lbl.config(text="%d / %d" % (self._gsearch_ptr + 1, n))
        self._show_message(msg)
        # İçerikte de vurgula
        self.root.after(100, lambda: self._highlight_global(self._gsv.get().strip()))

    def _highlight_global(self, query):
        if not query:
            return
        content = self._body.get("1.0", tk.END)
        self._body.tag_remove("highlight_g", "1.0", tk.END)
        for m in re.finditer(re.escape(query), content, re.IGNORECASE):
            s = "1.0 + %d chars" % m.start()
            e = "1.0 + %d chars" % m.end()
            self._body.tag_add("highlight_g", s, e)
        # İlk eşleşmeye kaydır
        first = self._body.tag_ranges("highlight_g")
        if first:
            self._body.see(first[0])

    # ── Mail içi arama ──────────────────────────────────────────────────
    def _search_in_body(self, backward=False):
        query = self._csv.get()
        if not query:
            return
        self._body.tag_remove("highlight", "1.0", tk.END)
        content = self._body.get("1.0", tk.END)
        matches = [m.start() for m in re.finditer(re.escape(query), content, re.IGNORECASE)]
        if not matches:
            self._c_lbl.config(text="Bulunamadı")
            return
        for m in re.finditer(re.escape(query), content, re.IGNORECASE):
            self._body.tag_add("highlight", "1.0 + %d chars" % m.start(),
                                            "1.0 + %d chars" % m.end())
        self._c_lbl.config(text=str(len(matches)) + " sonuç")
        pos = self._body.index(tk.INSERT)
        if not backward:
            nxt = next((m for m in matches if
                        self._body.compare("1.0 + %d chars" % m, ">", pos)), matches[0])
        else:
            nxt = next((m for m in reversed(matches) if
                        self._body.compare("1.0 + %d chars" % m, "<", pos)), matches[-1])
        self._body.mark_set(tk.INSERT, "1.0 + %d chars" % nxt)
        self._body.see("1.0 + %d chars" % nxt)

    def _clear_body_search(self):
        self._body.tag_remove("highlight",   "1.0", tk.END)
        self._body.tag_remove("highlight_g", "1.0", tk.END)
        self._csv.set("")
        self._c_lbl.config(text="")

    # ── Yardımcılar ─────────────────────────────────────────────────────
    def _clear_preview(self):
        for lbl in (self._l_subj, self._l_from, self._l_to, self._l_date):
            lbl.config(text="")
        self._att_frame.pack_forget()
        self._body.config(state=tk.NORMAL)
        self._body.delete("1.0", tk.END)
        self._body.config(state=tk.DISABLED)
        self._current_attachments = []

    def _status(self, msg):
        self._svar.set(msg)

    def _show_progress(self, show, label=""):
        if show:
            self._prog_lbl.config(text=label)
            self._prog_frame.pack(fill=tk.X, padx=8, pady=2)
            self._prog.start(12)
        else:
            self._prog.stop()
            self._prog_frame.pack_forget()

    def _cleanup(self):
        if self._tmpdir and os.path.isdir(self._tmpdir):
            shutil.rmtree(self._tmpdir, ignore_errors=True)
        self._tmpdir = None


if __name__ == "__main__":
    root = tk.Tk()
    app  = PSTViewer(root)
    root.mainloop()
