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
            const data = await res.json();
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
    const kindOf = (r) => ({ "ظاهر": "explicit", "متصل": "attached", "مستتر": "hidden", "منفصل": "separate" }[r.subject_status] || "");

    // اسم المرفوع معرّفاً: الفاعل / نائب الفاعل / اسم كان ...
    const roleDef = (r) => (r.subject_role === "فاعل" ? "الفاعل" : r.subject_role === "نائب فاعل" ? "نائب الفاعل" : r.subject_role || "الفاعل");

    const typeLabel = (r) => {
        if (r.category === "اسم فعل") return r.verb_type;            // «اسم فعل أمر» ...
        return `فعل ${r.verb_type}`;
    };

    // الفعل من غير حرف العطف الملتصق به (وكان ← كان)
    const bareVerb = (r) => {
        const m = (r.irab || "").match(/؛ و«([^»]+)»/);
        return m ? m[1] : r.word;
    };

    const LETTER = {
        "تاء الفاعل": "التاء", "نا الفاعلين": "«نا»", "ألف الاثنين": "الألف",
        "واو الجماعة": "الواو", "ياء المخاطبة": "الياء", "نون النسوة": "النون",
    };

    const subjectHeadline = (r) => {
        if (r.subject_status === "ظاهر") return { kind: "اسم ظاهر", value: r.explicit_subject };
        if (r.subject_status === "متصل") return { kind: "ضمير متصل", value: `${r.attached_subject} (${r.morph_pronoun})` };
        if (r.subject_status === "مستتر") return { kind: `ضمير مستتر ${r.hidden_type}`.trim(), value: `تقديره: ${r.pronoun}` };
        if (r.subject_status === "منفصل") return { kind: "ضمير منفصل", value: r.explicit_subject };
        return { kind: r.subject_status, value: "" };
    };

    function explain(r) {
        const out = [];
        const role = roleDef(r);
        const fromDiacritics = (r.reasons || []).find((x) => x.startsWith("حُسم بالتشكيل"));
        if (fromDiacritics) {
            const d = fromDiacritics.replace(/^حُسم بالتشكيل:?\s*/, "").trim();
            out.push(d === "حُسم بالتشكيل المكتوب على الكلمة" || !d ? "الحركات المكتوبة على الكلمة حسمت قراءتها." : `الحركة المكتوبة حسمت القراءة: ${d}.`.replace(/\.\.$/, "."));
        }

        if (r.voice === "مبني للمجهول") {
            out.push("الفعل مبنيٌّ للمجهول (لم يُذكر فاعله)، فالمرفوع به نائبُ فاعل لا فاعل.");
        }
        if ((r.verb_kind || "").includes("كان وأخواتها") || (r.verb_kind || "").includes("المقاربة") ||
            (r.verb_kind || "").includes("الشروع") || (r.verb_kind || "").includes("الرجاء")) {
            out.push(`«${bareVerb(r)}» فعلٌ ناسخ: لا يأخذ فاعلاً، بل يرفع اسماً (${role}) وينصب خبراً.`);
        }

        if (r.subject_status === "ظاهر") {
            out.push(`جاء بعد الفعل الاسمُ «${r.explicit_subject}» وهو مطابقٌ للفعل في التذكير والتأنيث، فهو ${role}، اسمٌ ظاهر مكتوب في الجملة.`);
            const why = (r.reasons || []).find((x) => !x.startsWith("حُسم بالتشكيل") && (x.includes("اسم ظاهر") || x.startsWith("«")));
            if (why && why.includes(":")) {
                const detail = why.split(":").slice(1).join(":").trim();
                out.push(detail.endsWith(".") ? detail : detail + ".");
            }
        } else if (r.subject_status === "منفصل") {
            out.push(`الجملة أسلوبُ حصر: نفيٌ قبل الفعل ثم «إلا»، وما بعد «إلا» هو ${role}.`);
            out.push(`وجاء ${role} ضميراً منفصلاً «${r.explicit_subject}» (مكتوباً مستقلاً عن الفعل)، لأن الضمير المتصل لا يقع بعد «إلا»؛ فهو مبنيٌّ في محل رفع ${r.subject_role || "فاعل"}.`);
            out.push(`ولهذا لا يُقدَّر في الفعل ضميرٌ مستتر، ف${role} مذكورٌ في الجملة.`);
        } else if (r.subject_status === "متصل") {
            const letter = LETTER[r.attached_subject] || "الضمير";
            out.push(`في آخر الفعل ${letter}، وهي «${r.attached_subject}»: ضميرٌ متصلٌ بارزٌ (مكتوب) يدلّ على (${r.morph_pronoun})، فهو ${role} في محل رفع.`);
            if (r.attached_subject === "تاء الفاعل") {
                out.push("وتاءُ الفاعل متحرّكة (تُ، تَ، تِ)، بخلاف تاء التأنيث الساكنة (تْ) التي هي حرفٌ لا محلّ له.");
            }
        } else if (r.subject_status === "مستتر") {
            const p = r.pronoun;
            if (r.category === "اسم فعل") {
                out.push(`«${bareVerb(r)}» اسمُ فعل: يدلّ على معنى الفعل ويعمل عمله، و${role} فيه ضميرٌ مستتر ${r.hidden_type} تقديره (${p}).`);
            } else if ((r.verb_kind || "").includes("التعجب")) {
                out.push(`في أسلوب التعجب «ما أفعلَ» يكون ${role} ضميراً مستتراً وجوباً تقديره (هو) يعود على «ما».`);
            } else if ((r.verb_kind || "").includes("الاستثناء")) {
                out.push(`«${bareVerb(r)}» بعد «ما» فعلُ استثناءٍ جامد، و${role} فيه ضميرٌ مستتر وجوباً تقديره (هو).`);
            } else if (r.hidden_type === "وجوباً") {
                const rule = {
                    "أمر|أنتَ": "فعلُ الأمر المسنَد إلى المفرد المذكر لا يظهر فاعله أبداً",
                    "مضارع|أنا": "الفعل المضارع المبدوء بالهمزة يدلّ على المتكلم المفرد",
                    "مضارع|نحن": "الفعل المضارع المبدوء بالنون يدلّ على المتكلمين",
                    "مضارع|أنتَ": "الفعل المضارع المبدوء بالتاء هنا للمخاطَب المفرد المذكر",
                }[`${r.verb_type}|${p}`];
                out.push(`${rule ? rule + "، ف" : ""}${role} ضميرٌ مستتر وجوباً تقديره (${p})، ولا يصحّ أن يحلّ محلَّه اسمٌ ظاهر؛ ولذلك سُمّي استتاره وجوباً.`);
            } else {
                out.push(`لم يأتِ بعد الفعل اسمٌ يصلح أن يكون ${role}، والفعل مسنَدٌ إلى الغائب، فـ${role} ضميرٌ مستتر جوازاً تقديره (${p}).`);
                if (r.antecedent) out.push(`والضمير (${p}) يعود على «${r.antecedent}».`);
                out.push(`ويجوز أن يحلّ محلَّه اسمٌ ظاهر (مثل: ${p === "هي" ? "ذهبتْ فاطمةُ" : "ذهب محمدٌ"})؛ ولذلك سُمّي استتاره جوازاً.`);
            }
            if (r.suffix_note && r.suffix_note.includes("التأنيث") && !(fromDiacritics || "").includes("التأنيث")) {
                out.push("والتاء في آخر الفعل تاءُ التأنيث الساكنة: حرفٌ يدلّ على أن الفاعل مؤنث، وليست هي الفاعل.");
            }
        }
        if (r.subject_status === "ظاهر" && r.suffix_note && r.suffix_note.includes("التأنيث") && !(fromDiacritics || "").includes("التأنيث")) {
            out.push("والتاء في آخر الفعل تاءُ التأنيث الساكنة، تدلّ على أن الفاعل مؤنث، وليست هي الفاعل.");
        }
        return [...new Set(out)];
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
                   ? `<span class="sep">|</span> فاعل ضمير منفصل: <b class="c-separate">${ar(n("منفصل"))}</b>` : ""}`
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
            const irab = [r.irab, r.subject_irab].filter(Boolean).join("\n").split("\n").filter(Boolean).map((x) => `<p>${esc(x)}</p>`).join("");
            const alts = (r.alternatives || []).length && !(r.reasons || []).some((x) => x.startsWith("حُسم بالتشكيل"))
                ? `<p class="alts"><b>بلا تشكيل تحتمل الكلمةُ أيضاً:</b> ${esc(r.alternatives.join("؛ "))}. اكتب الحركة على آخر الفعل لتحسم القراءة.</p>`
                : "";
            const conf = Math.round((Number(r.confidence) || 0) * 100);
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
                <footer class="vcard__foot" title="مدى ثقة المحلل بهذه القراءة">
                    <span class="conf"><i style="width:${conf}%"></i></span> الثقة ${ar(conf)}٪
                </footer>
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
            return [r.word, typeLabel(r), roleDef(r), h.kind, h.value, explain(r).join(" "), [r.irab, r.subject_irab].filter(Boolean).join(" ")].map(q).join(",");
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
