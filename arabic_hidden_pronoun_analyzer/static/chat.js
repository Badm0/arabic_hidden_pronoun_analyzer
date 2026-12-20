/* محلل الفاعل — منطق الواجهة */
(() => {
    "use strict";

    const $ = (s, root = document) => root.querySelector(s);
    const $$ = (s, root = document) => Array.from(root.querySelectorAll(s));
    const store = {
        get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } },
        set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* وضع التصفح الخاص */ } },
    };
    const esc = (v) => String(v ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
    const ar = (n) => String(n).replace(/\d/g, (d) => "٠١٢٣٤٥٦٧٨٩"[d]);
    const toast = (msg) => {
        const t = $("#toast");
        t.textContent = msg;
        t.classList.add("is-show");
        clearTimeout(toast._t);
        toast._t = setTimeout(() => t.classList.remove("is-show"), 2600);
    };

    const EXAMPLES = [
        { text: "طلعتِ الشمسُ، وكتبتُ الدرسَ.", tag: "تاء التأنيث وتاء الفاعل" },
        { text: "ذهبتْ إلى المدرسة، وذهبتُ إلى السوق.", tag: "الحركة تحسم نوع التاء" },
        { text: "الطلابُ يكتبون الدرسَ، والطالباتُ يكتبْنَ.", tag: "واو الجماعة ونون النسوة" },
        { text: "يا فاطمةُ اكتبي الدرسَ، ويا محمدُ اكتبْ.", tag: "ياء المخاطبة والمستتر وجوباً" },
        { text: "قُلْ هو اللهُ أحدٌ", tag: "فعل أمر: مستتر وجوباً" },
        { text: "قرأ الطالبُ الدرسَ ثم نام.", tag: "اسم ظاهر ومستتر جوازاً" },
        { text: "كان الجوُّ جميلاً، وأصبحنا في خير.", tag: "كان وأخواتها: اسم الناسخ" },
        { text: "كُتِبَ الدرسُ، وقيل إن الامتحان سهل.", tag: "المبني للمجهول: نائب الفاعل" },
        { text: "ما أجملَ السماءَ!", tag: "فعل التعجب" },
        { text: "ما نجحَ إلا أنتَ.", tag: "أسلوب الحصر: الفاعل ضمير منفصل" },
        { text: "فلا تقلْ لهما أفٍّ", tag: "لا الناهية واسم الفعل" },
        { text: "إذا الشعبُ يوماً أراد الحياة فلا بدّ أن يستجيب القدر", tag: "بيت شعر" },
        { text: "ضربْنا اللصَّ، وضربَنا الولدُ.", tag: "«نا» فاعلاً و«نا» مفعولاً به" },
    ];

    // ------------------------------------------------------------ المظهر: فاتح / داكن / تلقائي
    const darkQuery = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
    let themeMode = store.get("themeMode", "auto");
    const applyTheme = (animate) => {
        const dark = themeMode === "dark" || (themeMode === "auto" && darkQuery && darkQuery.matches);
        if (animate) {
            document.documentElement.classList.add("theme-anim");
            setTimeout(() => document.documentElement.classList.remove("theme-anim"), 400);
        }
        document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
        $$("[data-theme-mode]").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.themeMode === themeMode)));
    };
    $$("[data-theme-mode]").forEach((b) => b.addEventListener("click", () => {
        themeMode = b.dataset.themeMode;
        store.set("themeMode", themeMode);
        applyTheme(true);
    }));
    if (darkQuery && darkQuery.addEventListener) darkQuery.addEventListener("change", () => themeMode === "auto" && applyTheme(true));
    applyTheme(false);

    // ------------------------------------------------------------ الكتابة
    const input = $("#messageInput");
    const autosize = () => {
        input.style.height = "auto";
        input.style.height = Math.min(input.scrollHeight + 2, 420) + "px";
        $("#clearInput").hidden = !input.value.trim();
    };
    input.addEventListener("input", autosize);
    input.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); analyze(input.value); }
    });
    $("#analyzeBtn").addEventListener("click", () => analyze(input.value));
    $("#clearInput").addEventListener("click", () => {
        input.value = "";
        autosize();
        $("#results").hidden = true;
        input.focus();
    });
    $$(".harakat button").forEach((b) => b.addEventListener("click", () => {
        const pos = input.selectionStart ?? input.value.length;
        input.value = input.value.slice(0, pos) + b.dataset.mark + input.value.slice(pos);
        input.focus();
        input.setSelectionRange(pos + 1, pos + 1);
        autosize();
    }));

    // ------------------------------------------------------------ الملفات
    async function readFile(file) {
        if (!file) return;
        const ext = (file.name.split(".").pop() || "").toLowerCase();
        let text = "";
        try {
            if (ext === "docx") {
                const fd = new FormData();
                fd.append("file", file);
                const res = await fetch("/api/extract", { method: "POST", body: fd });
                const data = await res.json();
                if (!res.ok) throw new Error(data.error || "تعذّرت قراءة الملف");
                text = data.text;
            } else {
                text = await file.text();
                if (ext === "json") {
                    try {
                        const parts = [];
                        const walk = (v) => {
                            if (typeof v === "string") parts.push(v);
                            else if (Array.isArray(v)) v.forEach(walk);
                            else if (v && typeof v === "object") Object.values(v).forEach(walk);
                        };
                        walk(JSON.parse(text));
                        text = parts.join("\n");
                    } catch (e) { /* يبقى النص كما هو */ }
                } else if (ext === "csv" || ext === "tsv") {
                    text = text.split(/\r?\n/).map((l) => l.split(ext === "tsv" ? "\t" : ",").join(" ")).join("\n");
                }
            }
        } catch (err) {
            toast(err.message || "تعذّرت قراءة الملف");
            return;
        }
        text = text.replace(/\r/g, "").trim();
        if (!/[\u0621-\u064A]/.test(text)) { toast("لا يوجد نصٌّ عربيٌّ في هذا الملف"); return; }
        input.value = text;
        autosize();
        input.focus();
        toast(`استُورد نص «${file.name}». راجِعه ثم اضغط «حلِّل».`);
    }
    const fileInput = $("#fileInput");
    fileInput.addEventListener("change", () => { readFile(fileInput.files[0]); fileInput.value = ""; });
    const editor = $("#editor");
    ["dragenter", "dragover"].forEach((ev) => editor.addEventListener(ev, (e) => {
        if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files")) { e.preventDefault(); editor.classList.add("is-over"); }
    }));
    ["dragleave", "drop"].forEach((ev) => editor.addEventListener(ev, () => editor.classList.remove("is-over")));
    editor.addEventListener("drop", (e) => {
        if (e.dataTransfer && e.dataTransfer.files.length) { e.preventDefault(); readFile(e.dataTransfer.files[0]); }
    });

    // ------------------------------------------------------------ التحليل
    let lastRows = [];
    let lastText = "";

    async function analyze(text) {
        text = (text || "").trim();
        if (!text) { toast("اكتب جملةً أولاً"); input.focus(); return; }
        const btn = $("#analyzeBtn");
        btn.disabled = true;
        btn.classList.add("is-busy");
        try {
            const res = await fetch("/api/analyze", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ text }),
            });
            const data = await res.json().catch(() => { throw new Error("تعذّر الاتصال بالخادم أو كانت استجابته غير صالحة."); });
            if (!res.ok) throw new Error(data.error || "حدث خطأ أثناء التحليل");
            lastRows = data;
            lastText = text;
            render();
            addHistory(text, data);
            $("#results").hidden = false;
            $("#results").scrollIntoView({ behavior: "smooth", block: "start" });
        } catch (err) {
            toast(err.message || "تعذّر الاتصال بالخادم");
        } finally {
            btn.disabled = false;
            btn.classList.remove("is-busy");
        }
    }

    // ------------------------------------------------------------ صياغة الشرح
    const isVerbRow = (r) => r && r.subject_status && r.subject_status !== "لا فعل";
    const kindOf = (r) => ({ "ظاهر": "explicit", "متصل": "attached", "مستتر": "hidden", "منفصل": "separate", "نائب فاعل": "deputy", "اسم فعل ناسخ": "copular" }[r.subject_status] || "");

    // Display only information actually returned by the model.
    const roleDef = (r) => r.subject_role || "الفاعل";
    const typeLabel = (r) => `فعل ${r.verb_type || "غير محدد"}`;
    const subjectHeadline = (r) => ({
        kind: r.subject_kind || r.subject_status || "غير محدد",
        value: r.subject_text || r.explicit_subject || r.attached_subject || r.pronoun || "",
    });
    function explain(r) {
        const lines = [];
        if (r.subject_kind) lines.push(`نوع المرفوع بحسب النموذج: ${r.subject_kind}.`);
        if (r.subject_text) lines.push(r.subject_text);
        if (r.irab) lines.push(r.irab);
        if (r.matched === false) lines.push("لم تُطابق هذه النتيجة كلمةً في النص، لذا لم تُلوّن فيه.");
        return lines;
    }

    // ------------------------------------------------------------ العرض
    function render() {
        const verbs = lastRows.filter(isVerbRow);
        const n = (s) => verbs.filter((r) => r.subject_status === s).length;
        $("#summary").innerHTML = verbs.length
            ? `عدد الأفعال: <b>${ar(verbs.length)}</b>
               <span class="sep">|</span> فاعل اسم ظاهر: <b class="c-explicit">${ar(n("ظاهر"))}</b>
               <span class="sep">|</span> فاعل ضمير متصل: <b class="c-attached">${ar(n("متصل"))}</b>
               <span class="sep">|</span> فاعل ضمير مستتر: <b class="c-hidden">${ar(n("مستتر"))}</b>${n("منفصل")
                   ? `<span class="sep">|</span> فاعل ضمير منفصل: <b class="c-separate">${ar(n("منفصل"))}</b>` : ""}
               <span class="sep">|</span> نائب فاعل: <b class="c-deputy">${ar(n("نائب فاعل"))}</b>
               <span class="sep">|</span> اسم فعل ناسخ: <b class="c-copular">${ar(n("اسم فعل ناسخ"))}</b>`
            : "لم يُعثر على فعلٍ في هذا النص.";
        renderSentence();
        renderCards(verbs);
    }

    function renderSentence() {
        const box = $("#highlighted");
        box.innerHTML = "";
        const subjects = new Set(lastRows.filter((r) => ["ظاهر", "منفصل"].includes(r.subject_status)).map((r) => r.explicit_subject));
        let i = 0;
        lastText.split(/(\s+)/).forEach((part) => {
            if (!part.trim() || !/[\u0621-\u064A]/.test(part)) { box.appendChild(document.createTextNode(part)); return; }
            const idx = i++;
            const row = lastRows[idx] || {};
            const m = part.match(/^(.*?)([،؛؟!.,:;«»"'()\[\]\-…]*)$/s);
            const word = m ? m[1] : part;
            const punct = m ? m[2] : "";
            const span = document.createElement(isVerbRow(row) ? "button" : "span");
            span.textContent = word;
            if (isVerbRow(row)) {
                span.type = "button";
                span.className = `w w--${kindOf(row)}`;
                span.title = "اضغط لرؤية الشرح";
                span.addEventListener("click", () => {
                    const card = document.getElementById(`v-${idx}`);
                    if (card) {
                        card.scrollIntoView({ behavior: "smooth", block: "center" });
                        card.classList.remove("is-flash");
                        void card.offsetWidth;
                        card.classList.add("is-flash");
                    }
                });
            } else if (subjects.has(row.word)) {
                span.className = "w-subject";
                span.title = "فاعل اسم ظاهر";
            }
            box.appendChild(span);
            if (punct) box.appendChild(document.createTextNode(punct));
        });
    }

    function renderCards(verbs) {
        const wrap = $("#verbCards");
        if (!verbs.length) {
            wrap.innerHTML = `<p class="empty">لا يوجد فعلٌ في النص. جرّب جملةً فعليةً مثل: «كتب الطالبُ الدرسَ».</p>`;
            return;
        }
        wrap.innerHTML = lastRows.map((r, idx) => {
            if (!isVerbRow(r)) return "";
            const head = subjectHeadline(r);
            const tags = [typeLabel(r), r.voice, r.mood, r.verb_kind && !["تامّ", "تام"].includes(r.verb_kind) ? r.verb_kind : ""]
                .filter(Boolean).map((t, i) => `<span class="tag${i ? " tag--soft" : ""}">${esc(t)}</span>`).join("");
            const why = explain(r).map((x) => `<li>${esc(x)}</li>`).join("");
            const irab = [r.irab].filter(Boolean).join("\n").split("\n").filter(Boolean).map((x) => `<p>${esc(x)}</p>`).join("");
            const alts = (r.alternatives || []).length && !(r.reasons || []).some((x) => x.startsWith("حُسم بالتشكيل"))
                ? `<p class="alts"><b>بلا تشكيل تحتمل الكلمةُ أيضاً:</b> ${esc(r.alternatives.join("؛ "))}. اكتب الحركة على آخر الفعل لتحسم القراءة.</p>`
                : "";
            return `
            <article class="vcard vcard--${kindOf(r)}" id="v-${idx}">
                <header class="vcard__head">
                    <span class="vcard__word">${esc(r.word)}</span>
                    <div class="vcard__tags">${tags}</div>
                </header>
                <div class="vcard__subject">
                    <span class="vcard__role">${esc(roleDef(r))}</span>
                    <span class="vcard__kind">${esc(head.kind)}</span>
                    <span class="vcard__value">${esc(head.value)}</span>
                </div>
                <div class="vcard__why">
                    <h4>لماذا؟</h4>
                    <ul>${why}</ul>
                </div>
                ${alts}
                <details class="vcard__irab">
                    <summary>الإعراب الكامل</summary>
                    ${irab}
                </details>
            </article>`;
        }).join("");
    }

    // ------------------------------------------------------------ اللوحة الجانبية
    const drawer = $("#drawer");
    const openDrawer = (title, html) => {
        $("#drawerTitle").textContent = title;
        $("#drawerBody").innerHTML = html;
        drawer.classList.add("is-open");
        drawer.setAttribute("aria-hidden", "false");
    };
    const closeDrawer = () => { drawer.classList.remove("is-open"); drawer.setAttribute("aria-hidden", "true"); };
    $$("[data-close]", drawer).forEach((b) => b.addEventListener("click", closeDrawer));
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDrawer(); });

    const useText = (t) => { closeDrawer(); input.value = t; autosize(); analyze(t); };

    $("#examplesBtn").addEventListener("click", () => {
        openDrawer("أمثلة جاهزة", EXAMPLES.map((ex, i) => `
            <button type="button" class="list-item" data-ex="${i}">
                <span class="list-item__text">${esc(ex.text)}</span>
                <span class="list-item__meta">${esc(ex.tag)}</span>
            </button>`).join(""));
        $$("[data-ex]").forEach((b) => b.addEventListener("click", () => useText(EXAMPLES[Number(b.dataset.ex)].text)));
    });

    // ------------------------------------------------------------ السجل
    const HISTORY_KEY = "analysisHistory";
    const renderBadge = () => {
        const n = store.get(HISTORY_KEY, []).length;
        const b = $("#historyCount");
        b.hidden = !n;
        b.textContent = n > 99 ? "99+" : ar(n);
    };
    function addHistory(text, rows) {
        const h = store.get(HISTORY_KEY, []).filter((x) => x.text !== text);
        h.unshift({ text, time: Date.now(), verbs: rows.filter(isVerbRow).length });
        store.set(HISTORY_KEY, h.slice(0, 30));
        renderBadge();
    }
    $("#historyBtn").addEventListener("click", () => {
        const h = store.get(HISTORY_KEY, []);
        const items = h.map((x, i) => `
            <button type="button" class="list-item" data-h="${i}">
                <span class="list-item__text">${esc(x.text.length > 120 ? x.text.slice(0, 120) + "…" : x.text)}</span>
                <span class="list-item__meta">${new Date(x.time).toLocaleString("ar-IQ")} · عدد الأفعال: ${ar(x.verbs)}</span>
            </button>`).join("");
        openDrawer("التحليلات السابقة", (items || `<p class="empty">لا توجد تحليلات سابقة بعد.</p>`) +
            (h.length ? `<button type="button" class="btn btn--ghost btn--sm" id="clearHistory">مسح السجل</button>` : ""));
        $$("[data-h]").forEach((b) => b.addEventListener("click", () => useText(h[Number(b.dataset.h)].text)));
        const clr = $("#clearHistory");
        if (clr) clr.addEventListener("click", () => { store.set(HISTORY_KEY, []); renderBadge(); closeDrawer(); toast("مُسح السجل"); });
    });
    renderBadge();

    // ------------------------------------------------------------ التصدير
    $("#downloadCsv").addEventListener("click", () => {
        const q = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
        const head = ["الفعل", "نوعه", "المرفوع", "نوع المرفوع", "تقديره أو لفظه", "الشرح", "الإعراب"];
        const lines = [head.map(q).join(",")].concat(lastRows.filter(isVerbRow).map((r) => {
            const h = subjectHeadline(r);
            return [r.word, typeLabel(r), roleDef(r), h.kind, h.value, explain(r).join(" "), [r.irab].filter(Boolean).join(" ")].map(q).join(",");
        }));
        const url = URL.createObjectURL(new Blob(["\uFEFF" + lines.join("\n")], { type: "text/csv;charset=utf-8" }));
        const a = document.createElement("a");
        a.href = url; a.download = "تحليل_الفاعل.csv";
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
    $("#printBtn").addEventListener("click", () => {
        $$(".vcard__irab").forEach((d) => { d.open = true; });
        window.print();
    });

    autosize();
    input.focus();
})();
