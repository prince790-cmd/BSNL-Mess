function getDeviceId() {
    let id = localStorage.getItem("mess_device_id");
    if (!id) {
        id = "dev_" + Math.random().toString(36).substring(2, 12) + "_" + Date.now();
        localStorage.setItem("mess_device_id", id);
    }
    return id;
}

const pin = () => localStorage.getItem("mess_admin_pin") || "";
const role = () => localStorage.getItem("mess_admin_role") || "";
const aname = () => localStorage.getItem("mess_admin_name") || "";

function updateAdminUI() {
    const ok = Boolean(pin());
    document.getElementById("adminBadgeText").textContent = ok ? "Logged in: " + aname() : "";
    const btn = document.getElementById("adminToggleBtn");
    btn.textContent = ok ? "Logout" : "Admin / Committee Login";
    btn.classList.toggle("logged-in", ok);
    document.getElementById("adminControls").classList.toggle("hidden", !ok);
    document.getElementById("waShareBtn").classList.toggle("hidden", !ok);
    const isSuper = ok && role() === "super";
    document.getElementById("superAdminPanel").classList.toggle("hidden", !isSuper);
    if (isSuper) loadCoreAdmins();
}

async function handleAdminAuth() {
    if (pin()) {
        localStorage.removeItem("mess_admin_pin");
        localStorage.removeItem("mess_admin_role");
        localStorage.removeItem("mess_admin_name");
        updateAdminUI(); loadMess(); loadPoll(); return;
    }
    const p = prompt("Enter Admin or Committee PIN:");
    if (!p) return;
    const res = await fetch("/admin/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pin: p })
    });
    if (res.ok) {
        const d = await res.json();
        localStorage.setItem("mess_admin_pin", p);
        localStorage.setItem("mess_admin_role", d.role);
        localStorage.setItem("mess_admin_name", d.name);
        updateAdminUI(); loadMess(); loadPoll();
    } else alert("Galat PIN!");
}

async function loadCoreAdmins() {
    const res = await fetch("/admin/team", { headers: { "X-Admin-Pin": pin() } });
    if (!res.ok) return;
    const d = await res.json();
    document.getElementById("coreAdminList").innerHTML = d.admins.map(a =>
        `<div class="review-item" style="padding:8px 12px;"><span><b>${a.name}</b> — PIN: <code>${a.pin}</code></span><button class="del-btn" onclick="removeCoreAdmin(${a.id})">Remove</button></div>`
    ).join("");
}

async function addCoreAdmin() {
    const n = document.getElementById("newAdminName").value.trim();
    const p = document.getElementById("newAdminPin").value.trim();
    if (!n || !p) return alert("Enter name & PIN");
    const res = await fetch("/admin/team", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Admin-Pin": pin() },
        body: JSON.stringify({ name: n, pin: p })
    });
    const d = await res.json();
    if (!res.ok) return alert(d.detail || "Error");
    document.getElementById("newAdminName").value = "";
    document.getElementById("newAdminPin").value = "";
    loadCoreAdmins();
}

async function removeCoreAdmin(id) {
    await fetch("/admin/team/" + id, { method: "DELETE", headers: { "X-Admin-Pin": pin() } });
    loadCoreAdmins();
}

function addPollOptionInput() {
    const container = document.getElementById("pollOptionsContainer");
    const count = container.children.length + 1;
    const row = document.createElement("div");
    row.className = "opt-row";
    row.innerHTML = `<input type="text" class="poll-opt-input" placeholder="Option ${count}"><button type="button" class="del-btn" onclick="this.parentElement.remove()">X</button>`;
    container.appendChild(row);
}

async function createPoll() {
    const q = document.getElementById("pollQ").value.trim();
    const inputs = Array.from(document.querySelectorAll(".poll-opt-input"));
    const options = inputs.map(i => i.value.trim()).filter(v => v.length > 0);
    if (!q || options.length < 2) return alert("Question aur kam se kam 2 options dalein!");

    const res = await fetch("/polls/", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Admin-Pin": pin() },
        body: JSON.stringify({ question: q, options: options })
    });
    if (!res.ok) return alert("Unauthorized!");

    document.getElementById("pollQ").value = "";
    document.getElementById("pollOptionsContainer").innerHTML = `
        <div class="opt-row"><input type="text" class="poll-opt-input" placeholder="Option 1"></div>
        <div class="opt-row"><input type="text" class="poll-opt-input" placeholder="Option 2"></div>`;
    loadPoll();
}

async function loadPoll() {
    const res = await fetch("/polls/", { headers: { "X-Device-Id": getDeviceId() } });
    const d = await res.json();
    const box = document.getElementById("activePollBox");
    const ok = Boolean(pin());

    if (!d.poll) {
        box.innerHTML = "<p style='color:#94a3b8;font-size:13px;'>Abhi koi active poll nahi hai.</p>";
        return;
    }

    const p = d.poll;
    const userVoted = d.user_voted;
    const hasVoted = userVoted !== null && userVoted !== undefined;
    const tot = p.options.reduce((sum, o) => sum + o.votes, 0);
    const pct = v => tot > 0 ? Math.round((v / tot) * 100) : 0;

    const optsHtml = p.options.map((o, idx) => {
        const isMyChoice = hasVoted && userVoted === idx;
        const borderStyle = isMyChoice ? "border-color: #10b981; background: rgba(16, 185, 129, 0.14);" : "";
        return `
        <div class="poll-opt" style="${borderStyle} cursor: pointer;" onclick="votePoll(${p.id}, ${idx})">
            <span>${idx + 1}. ${o.text} ${isMyChoice ? "<b style='color:#34d399; margin-left:6px;'>✓ (Your Vote)</b>" : ""}</span>
            <b>${o.votes} votes (${pct(o.votes)}%)</b>
        </div>`;
    }).join("");

    box.innerHTML = `
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px; flex-wrap:wrap; gap:8px;">
            <span style="font-weight:bold; color:#fbbf24;">📊 ${p.question} (${tot} Total Votes)</span>
            <div style="display:flex; gap:8px; align-items:center;">
                ${hasVoted ? `<span class="pill" style="color:#34d399;">✓ Voted (Click another to switch)</span>` : ""}
                ${ok ? `<button type="button" class="del-btn" onclick="deletePoll(${p.id})">Delete Poll</button>` : ""}
            </div>
        </div>
        ${optsHtml}`;
}

async function votePoll(id, optIdx) {
    await fetch(`/polls/${id}/vote/${optIdx}`, {
        method: "POST",
        headers: { "X-Device-Id": getDeviceId() }
    });
    loadPoll();
}

async function deletePoll(id) {
    if (!confirm("Kya aap sach mein yeh poll hatana chahte hain?")) return;
    await fetch("/polls/" + id, { method: "DELETE", headers: { "X-Admin-Pin": pin() } });
    loadPoll();
}

async function loadMess() {
    const res = await fetch("/mess/");
    const d = await res.json();
    const ok = Boolean(pin());
    document.getElementById("overallVerdict").textContent = d.verdict;
    const lines = d.meal_cards.map(m => m.meal + " (" + m.menu + "): " + m.avg + "★ [" + m.votes + " votes]").join("\n");
    const rep = "🍽️ *OFFICIAL HOSTEL MESS REPORT*\n" + d.verdict + "\n\n" + lines + "\n\n— By " + (aname() || "Admin");
    document.getElementById("waShareBtn").onclick = () => {
        navigator.clipboard.writeText(rep);
        alert("Report Copied! WhatsApp khul raha hai, group mein Paste (Cmd+V) karein.");
        window.open("https://whatsapp.com", "_blank");
    };
    document.getElementById("mealCards").innerHTML = d.meal_cards.map(m =>
        `<div class="stat-card"><h4>${m.meal}</h4><div class="menu-txt">${m.menu}</div><div class="score">${m.avg} ★</div><div class="votes">${m.votes} Votes</div></div>`
    ).join("");
    document.getElementById("messList").innerHTML = d.reviews.map(r =>
        `<div class="review-item"><div><b>${r.student_name}</b> • ${r.meal} • <span style="color:#fbbf24;">${r.rating} ★</span><div>"${r.comment}"</div></div><div style="display:flex;gap:8px;align-items:center;"><span class="pill">${r.sentiment}</span>${ok ? `<button class="del-btn" onclick="delMess(${r.id})">Delete</button>` : ""}</div></div>`
    ).join("");
}

async function updateMenu() {
    const items = document.getElementById("menuItems").value.trim();
    if (!items) return alert("Enter dishes!");
    await fetch("/menu/", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Admin-Pin": pin() },
        body: JSON.stringify({ meal: document.getElementById("menuMeal").value, items: items })
    });
    document.getElementById("menuItems").value = "";
    loadMess();
}

async function submitMess() {
    const comment = document.getElementById("mealComment").value.trim();
    if (!comment) return alert("Write feedback!");
    await fetch("/mess/", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            student_name: document.getElementById("studentName").value,
            meal: document.getElementById("mealType").value,
            rating: parseInt(document.getElementById("mealRating").value),
            comment: comment
        })
    });
    document.getElementById("mealComment").value = "";
    loadMess();
}

async function delMess(id) {
    await fetch("/mess/" + id, { method: "DELETE", headers: { "X-Admin-Pin": pin() } });
    loadMess();
}

updateAdminUI();
loadMess();
loadPoll();
