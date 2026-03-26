const API_URL = "http://localhost:8000";
let userId = localStorage.getItem("user_id");

// Login/Register
const authForm = document.getElementById("authForm");
if (authForm) {
    authForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const username = document.getElementById("username").value;
        const role = document.getElementById("role").value;

        try {
            const res = await fetch(`${API_URL}/auth/register`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ username, password: "password", role })
            });
            const data = await res.json();
            if (data.id) {
                localStorage.setItem("user_id", data.id);
                localStorage.setItem("role", role);
                window.location.href = role === "patient" ? "patient_dashboard.html" : "doctor_dashboard.html";
            }
        } catch (err) {
            console.error(err);
            alert("Auth failed. Ensure backend is running.");
        }
    });
}

function logout() {
    localStorage.clear();
    window.location.href = "index.html";
}

// Magic Dropzone Setup
function setupDropzone() {
    const dropzone = document.getElementById("dropzone");
    const fileInput = document.getElementById("reportFile");

    if (!dropzone) return;

    ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(eventName => {
        dropzone.addEventListener(eventName, e => {
            e.preventDefault();
            e.stopPropagation();
        }, false);
    });

    ['dragenter', 'dragover'].forEach(eventName => {
        dropzone.addEventListener(eventName, () => dropzone.classList.add('dragover'), false);
    });

    ['dragleave', 'drop'].forEach(eventName => {
        dropzone.addEventListener(eventName, () => dropzone.classList.remove('dragover'), false);
    });

    dropzone.addEventListener('drop', e => {
        const dt = e.dataTransfer;
        const file = dt.files[0];
        if (file) uploadReport(file);
    }, false);

    fileInput.addEventListener('change', () => {
        if (fileInput.files[0]) uploadReport(fileInput.files[0]);
    });
}

// Upload & Process
async function uploadReport(droppedFile = null) {
    const fileInput = document.getElementById("reportFile");
    const file = droppedFile || fileInput.files[0];
    if (!file) return;

    const formData = new FormData();
    formData.append("file", file);

    const loader = document.getElementById("uploadLoader");
    const statusText = document.getElementById("uploadStatus");
    if (loader) loader.style.display = "block";
    if (statusText) statusText.innerText = "Analyzing Lab Data...";

    try {
        const res = await fetch(`${API_URL}/upload?user_id=${userId}`, {
            method: "POST",
            body: formData
        });
        const data = await res.json();

        if (data.recommendation && document.getElementById("recommendationText")) {
            // Role-based display for summary
            const isDoctor = window.location.href.includes("doctor_dashboard");
            document.getElementById("recommendationText").innerText = isDoctor ? (data.doctor_summary || data.recommendation) : data.recommendation;
        }

        if (data.abnormalities) {
            renderAbnormalities(data.abnormalities);
        }

        if (statusText) statusText.innerText = "Analysis Complete!";
        if (document.getElementById("trendChart")) loadHistory();

    } catch (err) {
        console.error(err);
        if (loader) loader.style.display = "none";
        alert("Upload failed.");
    }
}

function renderAbnormalities(abnormalities) {
    const list = document.getElementById("abnormalityList");
    if (!list) return;

    list.innerHTML = abnormalities.map(ab =>
        `<div class="status-card status-${ab.status}">
            <strong>${ab.test_name}</strong>: ${ab.value} ${ab.unit}
            <span style="float: right; font-size: 0.8em; opacity: 0.8;">${ab.status}</span>
        </div>`
    ).join("");
}


// Load History & Chart
async function loadHistory() {
    if (!document.getElementById("trendChart")) return;

    try {
        const res = await fetch(`${API_URL}/reports/${userId}`);
        const reports = await res.json();

        if (historyDiv) {
            historyDiv.innerHTML = reports.map(r =>
                `<div style="padding: 1rem; border-bottom: 1px solid var(--border-glass);">
                    <strong style="color: var(--primary);">${r.filename}</strong>
                    <br><span style="color: var(--text-sec); font-size: 0.85em;">${new Date(r.created_at).toLocaleDateString()}</span>
                </div>`
            ).join("");
        }

        fetchTrends();

    } catch (err) {
        console.error(err);
    }
}

async function fetchTrends() {
    const chartEl = document.getElementById('trendChart');
    if (!chartEl) return;

    try {
        const res = await fetch(`${API_URL}/reports/${userId}/trends`);
        const trendsData = await res.json();
        renderChart(trendsData);
    } catch (err) {
        console.error("Trends fetch error:", err);
    }
}

function renderChart(trendsData) {
    const chartEl = document.getElementById('trendChart');
    if (!chartEl) return;
    const ctx = chartEl.getContext('2d');

    // Destroy existing chart if it exists
    if (window.myTrendChart) {
        window.myTrendChart.destroy();
    }

    const datasets = [];
    let labels = [];
    const colors = ['#58a6ff', '#238636', '#da3633', '#f0883e', '#8957e5'];

    let i = 0;
    for (const [testName, points] of Object.entries(trendsData)) {
        if (labels.length === 0) {
            labels = points.map(p => p.date);
        }

        datasets.push({
            label: `${testName} (${points[0].unit})`,
            data: points.map(p => p.value),
            borderColor: colors[i % colors.length],
            backgroundColor: 'rgba(255, 255, 255, 0.05)',
            tension: 0.4,
            fill: false,
            pointBackgroundColor: colors[i % colors.length]
        });
        i++;
    }

    window.myTrendChart = new Chart(ctx, {
        type: 'line',
        data: {
            labels: labels,
            datasets: datasets
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { labels: { color: 'white', font: { family: 'Inter', size: 10 } } }
            },
            scales: {
                y: { grid: { color: 'rgba(255,255,255,0.05)' }, ticks: { color: 'rgba(255,255,255,0.6)' } },
                x: { grid: { display: false }, ticks: { color: 'rgba(255,255,255,0.6)' } }
            }
        }
    });
}
