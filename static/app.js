/* ========================================
   PodBrief - Frontend Application
   ======================================== */

// ---------------------------------------------------------------------------
// Navigation
// ---------------------------------------------------------------------------

document.querySelectorAll(".nav-link").forEach((link) => {
    link.addEventListener("click", (e) => {
        e.preventDefault();
        const view = link.dataset.view;
        switchView(view);
    });
});

function switchView(viewName) {
    document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
    document.querySelectorAll(".nav-link").forEach((l) => l.classList.remove("active"));

    document.getElementById(`view-${viewName}`).classList.add("active");
    document.querySelector(`.nav-link[data-view="${viewName}"]`).classList.add("active");

    // Load data when switching views
    if (viewName === "subscriptions") loadSubscriptions();
    if (viewName === "episodes") loadEpisodes();
    if (viewName === "digest") loadLatestDigest();
}

// ---------------------------------------------------------------------------
// Search
// ---------------------------------------------------------------------------

document.getElementById("search-input").addEventListener("keydown", (e) => {
    if (e.key === "Enter") searchPodcasts();
});

async function searchPodcasts() {
    const query = document.getElementById("search-input").value.trim();
    if (!query) return;

    const container = document.getElementById("search-results");
    container.innerHTML = '<div class="empty-state"><span class="spinner"></span> Searching...</div>';

    try {
        const res = await fetch(`/api/search?q=${encodeURIComponent(query)}`);
        const podcasts = await res.json();

        if (podcasts.length === 0) {
            container.innerHTML = '<div class="empty-state">No podcasts found. Try a different search term.</div>';
            return;
        }

        container.innerHTML = podcasts.map((p) => `
            <div class="podcast-card">
                <img src="${escapeHtml(p.artworkUrl)}" alt="" onerror="this.src='data:image/svg+xml,<svg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 80 80%22><rect fill=%22%23333%22 width=%2280%22 height=%2280%22/><text x=%2240%22 y=%2245%22 text-anchor=%22middle%22 fill=%22%23888%22 font-size=%2232%22>?</text></svg>'">
                <div class="podcast-card-info">
                    <h3 title="${escapeHtml(p.title)}">${escapeHtml(p.title)}</h3>
                    <div class="author">${escapeHtml(p.author)}</div>
                    <div class="podcast-card-actions">
                        <button class="btn btn-primary btn-sm" onclick='subscribePodcast(${JSON.stringify(p).replace(/'/g, "&#39;")})'>
                            + Subscribe
                        </button>
                    </div>
                </div>
            </div>
        `).join("");
    } catch (err) {
        container.innerHTML = '<div class="empty-state">Search failed. Please try again.</div>';
        console.error(err);
    }
}

// ---------------------------------------------------------------------------
// Subscriptions
// ---------------------------------------------------------------------------

async function subscribePodcast(podcast) {
    try {
        const res = await fetch("/api/subscriptions", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(podcast),
        });

        if (res.status === 409) {
            showToast("Already subscribed to this podcast", "error");
            return;
        }

        if (!res.ok) throw new Error("Subscribe failed");
        showToast(`Subscribed to ${podcast.title}!`, "success");
    } catch (err) {
        showToast("Failed to subscribe", "error");
        console.error(err);
    }
}

async function loadSubscriptions() {
    const container = document.getElementById("subscriptions-list");
    container.innerHTML = '<div class="empty-state"><span class="spinner"></span> Loading...</div>';

    try {
        const res = await fetch("/api/subscriptions");
        const subs = await res.json();

        if (subs.length === 0) {
            container.innerHTML = '<div class="empty-state">No subscriptions yet. Go to Discover to find podcasts!</div>';
            return;
        }

        container.innerHTML = subs.map((p) => `
            <div class="podcast-card">
                <img src="${escapeHtml(p.artwork_url)}" alt="" onerror="this.src='data:image/svg+xml,<svg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 80 80%22><rect fill=%22%23333%22 width=%2280%22 height=%2280%22/><text x=%2240%22 y=%2245%22 text-anchor=%22middle%22 fill=%22%23888%22 font-size=%2232%22>?</text></svg>'">
                <div class="podcast-card-info">
                    <h3 title="${escapeHtml(p.title)}">${escapeHtml(p.title)}</h3>
                    <div class="author">${escapeHtml(p.author || "")}</div>
                    <div class="podcast-card-actions">
                        <button class="btn btn-secondary btn-sm" onclick="viewEpisodes(${p.id}, '${escapeHtml(p.title)}')">
                            Episodes
                        </button>
                        <button class="btn btn-danger btn-sm" onclick="unsubscribe(${p.id}, '${escapeHtml(p.title)}')">
                            Unsubscribe
                        </button>
                    </div>
                </div>
            </div>
        `).join("");
    } catch (err) {
        container.innerHTML = '<div class="empty-state">Failed to load subscriptions.</div>';
        console.error(err);
    }
}

async function unsubscribe(podcastId, title) {
    if (!confirm(`Unsubscribe from "${title}"?`)) return;

    try {
        await fetch(`/api/subscriptions/${podcastId}`, { method: "DELETE" });
        showToast(`Unsubscribed from ${title}`, "success");
        loadSubscriptions();
    } catch (err) {
        showToast("Failed to unsubscribe", "error");
    }
}

async function refreshEpisodes() {
    showToast("Refreshing episodes from feeds...", "success");
    try {
        const res = await fetch("/api/refresh", { method: "POST" });
        const data = await res.json();
        showToast(`Found ${data.new_episodes} episodes`, "success");
    } catch (err) {
        showToast("Refresh failed", "error");
    }
}

// ---------------------------------------------------------------------------
// Episodes
// ---------------------------------------------------------------------------

async function loadEpisodes(podcastId) {
    const container = document.getElementById("episodes-list");
    container.innerHTML = '<div class="empty-state"><span class="spinner"></span> Loading episodes...</div>';

    const url = podcastId ? `/api/episodes?podcast_id=${podcastId}` : "/api/episodes";

    try {
        const res = await fetch(url);
        const episodes = await res.json();

        if (episodes.length === 0) {
            container.innerHTML = '<div class="empty-state">No episodes found. Subscribe to podcasts and refresh to fetch episodes.</div>';
            return;
        }

        container.innerHTML = episodes.map((ep) => `
            <div class="episode-card" id="episode-${ep.id}">
                <div class="episode-header">
                    <h3>${escapeHtml(ep.title)}</h3>
                </div>
                <div class="episode-meta">
                    <span>${escapeHtml(ep.podcast_title || "")}</span>
                    <span>${formatDate(ep.published_at)}</span>
                    ${ep.duration ? `<span>${escapeHtml(ep.duration)}</span>` : ""}
                </div>
                <div class="episode-description">${escapeHtml(stripHtml(ep.description || ""))}</div>
                <div class="episode-actions">
                    ${ep.summary
                        ? `<button class="btn btn-secondary btn-sm" onclick="toggleSummary(${ep.id})">Show Summary</button>
                           <button class="btn btn-accent btn-sm" onclick="speakText(\`${escapeJs(ep.summary)}\`)">
                               Listen to Summary
                           </button>`
                        : `<button class="btn btn-primary btn-sm" onclick="summarizeEpisode(${ep.id}, this)">
                               Summarize
                           </button>`
                    }
                    ${ep.audio_url ? `<a href="${escapeHtml(ep.audio_url)}" target="_blank" class="btn btn-secondary btn-sm">Original Audio</a>` : ""}
                </div>
                ${ep.summary ? `<div class="episode-summary" id="summary-${ep.id}" style="display:none">${escapeHtml(ep.summary)}</div>` : ""}
            </div>
        `).join("");
    } catch (err) {
        container.innerHTML = '<div class="empty-state">Failed to load episodes.</div>';
        console.error(err);
    }
}

function viewEpisodes(podcastId, title) {
    switchView("episodes");
    document.getElementById("episodes-subtitle").textContent = `Episodes from ${title}`;
    loadEpisodes(podcastId);
}

function toggleSummary(episodeId) {
    const el = document.getElementById(`summary-${episodeId}`);
    if (el) {
        el.style.display = el.style.display === "none" ? "block" : "none";
    }
}

async function summarizeEpisode(episodeId, btn) {
    const originalText = btn.textContent;
    btn.innerHTML = '<span class="spinner"></span> Summarizing...';
    btn.disabled = true;

    try {
        const res = await fetch(`/api/episodes/${episodeId}/summarize`, { method: "POST" });
        if (!res.ok) throw new Error("Summarization failed");

        const data = await res.json();
        const card = document.getElementById(`episode-${episodeId}`);

        // Replace the summarize button with show summary + listen buttons
        const actionsDiv = card.querySelector(".episode-actions");
        const summarizeBtn = actionsDiv.querySelector("button");
        summarizeBtn.outerHTML = `
            <button class="btn btn-secondary btn-sm" onclick="toggleSummary(${episodeId})">Show Summary</button>
            <button class="btn btn-accent btn-sm" onclick="speakText(\`${escapeJs(data.summary)}\`)">
                Listen to Summary
            </button>
        `;

        // Add the summary text
        const summaryDiv = document.createElement("div");
        summaryDiv.className = "episode-summary";
        summaryDiv.id = `summary-${episodeId}`;
        summaryDiv.textContent = data.summary;
        card.appendChild(summaryDiv);

        showToast("Summary generated!", "success");
    } catch (err) {
        btn.textContent = originalText;
        btn.disabled = false;
        showToast("Failed to generate summary", "error");
        console.error(err);
    }
}

// ---------------------------------------------------------------------------
// Daily Digest
// ---------------------------------------------------------------------------

async function loadLatestDigest() {
    try {
        const res = await fetch("/api/digest/latest");
        const digest = await res.json();

        const container = document.getElementById("digest-content");
        const playBtn = document.getElementById("btn-play-digest");

        if (digest && digest.summary_text) {
            container.innerHTML = `
                <h3>Digest for ${digest.digest_date} (${digest.episode_count} episodes)</h3>
                <p>${escapeHtml(digest.summary_text)}</p>
            `;
            playBtn.disabled = false;
            document.getElementById("tts-controls").style.display = "flex";
            window._currentDigest = digest.summary_text;
        }
    } catch (err) {
        console.error("Failed to load digest", err);
    }
}

async function generateDigest() {
    const btn = document.getElementById("btn-generate-digest");
    btn.innerHTML = '<span class="spinner"></span> Generating...';
    btn.disabled = true;

    try {
        const res = await fetch("/api/digest/generate", { method: "POST" });
        if (!res.ok) {
            const data = await res.json();
            throw new Error(data.error || "Failed to generate digest");
        }

        const digest = await res.json();
        const container = document.getElementById("digest-content");
        container.innerHTML = `
            <h3>Digest for ${digest.digest_date} (${digest.episode_count} episodes)</h3>
            <p>${escapeHtml(digest.summary_text)}</p>
        `;

        document.getElementById("btn-play-digest").disabled = false;
        document.getElementById("tts-controls").style.display = "flex";
        window._currentDigest = digest.summary_text;

        showToast("Digest generated!", "success");
    } catch (err) {
        showToast(err.message || "Failed to generate digest", "error");
    } finally {
        btn.innerHTML = "Generate Today's Digest";
        btn.disabled = false;
    }
}

// ---------------------------------------------------------------------------
// Text-to-Speech
// ---------------------------------------------------------------------------

let currentUtterance = null;

function initVoices() {
    const select = document.getElementById("tts-voice");
    const voices = speechSynthesis.getVoices();

    select.innerHTML = voices
        .filter((v) => v.lang.startsWith("en"))
        .map((v, i) => `<option value="${i}" ${v.default ? "selected" : ""}>${v.name} (${v.lang})</option>`)
        .join("");
}

if (typeof speechSynthesis !== "undefined") {
    speechSynthesis.onvoiceschanged = initVoices;
    initVoices();
}

document.getElementById("tts-rate").addEventListener("input", function () {
    document.getElementById("tts-rate-label").textContent = this.value + "x";
});

function speakText(text) {
    if (!("speechSynthesis" in window)) {
        showToast("Text-to-speech not supported in this browser", "error");
        return;
    }

    speechSynthesis.cancel();

    // Split into chunks for long text (browsers have limits)
    const chunks = splitTextIntoChunks(text, 200);
    speakChunks(chunks, 0);
}

function splitTextIntoChunks(text, maxWords) {
    const words = text.split(/\s+/);
    const chunks = [];
    for (let i = 0; i < words.length; i += maxWords) {
        chunks.push(words.slice(i, i + maxWords).join(" "));
    }
    return chunks;
}

function speakChunks(chunks, index) {
    if (index >= chunks.length) {
        document.getElementById("btn-stop-digest").style.display = "none";
        return;
    }

    const utterance = new SpeechSynthesisUtterance(chunks[index]);
    currentUtterance = utterance;

    const voices = speechSynthesis.getVoices().filter((v) => v.lang.startsWith("en"));
    const voiceSelect = document.getElementById("tts-voice");
    if (voices.length > 0 && voiceSelect.value) {
        utterance.voice = voices[parseInt(voiceSelect.value)];
    }

    utterance.rate = parseFloat(document.getElementById("tts-rate").value);
    utterance.onend = () => speakChunks(chunks, index + 1);
    utterance.onerror = () => {
        document.getElementById("btn-stop-digest").style.display = "none";
    };

    document.getElementById("btn-stop-digest").style.display = "inline-flex";
    speechSynthesis.speak(utterance);
}

function playDigest() {
    if (window._currentDigest) {
        speakText(window._currentDigest);
    }
}

function stopSpeech() {
    speechSynthesis.cancel();
    document.getElementById("btn-stop-digest").style.display = "none";
}

// ---------------------------------------------------------------------------
// Utilities
// ---------------------------------------------------------------------------

function escapeHtml(str) {
    if (!str) return "";
    const div = document.createElement("div");
    div.textContent = str;
    return div.innerHTML;
}

function escapeJs(str) {
    if (!str) return "";
    return str.replace(/\\/g, "\\\\").replace(/`/g, "\\`").replace(/\$/g, "\\$");
}

function stripHtml(html) {
    const tmp = document.createElement("div");
    tmp.innerHTML = html;
    return tmp.textContent || tmp.innerText || "";
}

function formatDate(dateStr) {
    if (!dateStr) return "";
    try {
        const d = new Date(dateStr);
        if (isNaN(d.getTime())) return dateStr;
        return d.toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" });
    } catch {
        return dateStr;
    }
}

function showToast(message, type = "success") {
    const toast = document.getElementById("toast");
    toast.textContent = message;
    toast.className = `toast show ${type}`;
    setTimeout(() => {
        toast.className = "toast";
    }, 3000);
}

// ---------------------------------------------------------------------------
// Initial load
// ---------------------------------------------------------------------------

loadLatestDigest();
