// Global State
let currentPrediction = null;

// ============================================
// Navigation & UI
// ============================================

function switchTab(tabName) {
    document.querySelectorAll('main').forEach(el => el.style.display = 'none');
    document.getElementById(`tab-${tabName}`).style.display = 'block';

    document.querySelectorAll('.nav-item').forEach(el => el.classList.remove('active'));
    event.currentTarget.classList.add('active');

    if (tabName === 'inventory') {
        fetchInventory();
    }
}

function openScanModal() {
    document.getElementById('scan-modal').classList.add('active');
    resetModal();
}

function closeScanModal() {
    document.getElementById('scan-modal').classList.remove('active');
}

function resetModal() {
    document.getElementById('preview-img').style.display = 'none';
    document.getElementById('upload-placeholder').style.display = 'block';
    document.getElementById('analysis-result').style.display = 'none';
    document.getElementById('btn-analyze').style.display = 'block';
    document.getElementById('btn-save').style.display = 'none';
    document.getElementById('file-input').value = '';
    currentPrediction = null;
}

// ============================================
// Core Logic: Upload & Predict
// ============================================

async function handleFileSelect(input) {
    if (input.files && input.files[0]) {
        const file = input.files[0];

        // Show Preview
        const reader = new FileReader();
        reader.onload = function (e) {
            const img = document.getElementById('preview-img');
            img.src = e.target.result;
            img.style.display = 'block';
            document.getElementById('upload-placeholder').style.display = 'none';
        }
        reader.readAsDataURL(file);

        // Auto Analyze
        await analyzeImage(file);
    }
}

async function analyzeImage(file) {
    const btn = document.getElementById('btn-analyze');
    btn.innerText = 'Analyzing...';
    btn.disabled = true;

    const formData = new FormData();
    formData.append('file', file);

    try {
        const response = await fetch('/api/predict', {
            method: 'POST',
            body: formData
        });
        const data = await response.json();

        if (data.status === 'error') {
            alert('Error: ' + data.message);
            return;
        }

        // Show Results
        currentPrediction = data;
        const badge = document.getElementById('pred-badge');
        badge.innerText = data.prediction.toUpperCase();
        badge.className = `status-indicator status-${data.prediction.toLowerCase()}`;

        document.getElementById('pred-conf').innerHTML = `
            <strong>Detected:</strong> ${data.detected_object} <br>
            <strong>Rotten Score:</strong> ${data.rotten_percent}%
        `;
        document.getElementById('pred-rec').innerText = data.recommendation;
        document.getElementById('analysis-result').style.display = 'block';

        // Swap Buttons
        btn.style.display = 'none';
        document.getElementById('btn-save').style.display = 'block';

    } catch (e) {
        console.error(e);
        alert('Failed to connect to server.');
    } finally {
        btn.innerText = 'Select Image';
        btn.disabled = false;
    }
}

async function saveItem() {
    if (!currentPrediction) return;

    // Simple prompt for name (could be automated later)
    const name = prompt("What is this item?", "Apple");
    if (!name) return;

    const formData = new FormData();
    formData.append('name', name);
    formData.append('status', currentPrediction.prediction);
    formData.append('confidence', currentPrediction.confidence);
    formData.append('image_url', currentPrediction.image_path);

    try {
        await fetch('/api/inventory/add', {
            method: 'POST',
            body: formData
        });
        closeScanModal();
        showToast('Success', `${name} added to your fridge!`);
        fetchInventory(); // Update lists
        fetchStats();
    } catch (e) {
        alert('Failed to save item.');
    }
}

// ============================================
// Data Fetching
// ============================================

async function fetchInventory() {
    try {
        const response = await fetch('/api/inventory');
        const items = await response.json();

        const list = document.getElementById('inventory-list');
        list.innerHTML = '';

        if (items.length === 0) {
            list.innerHTML = '<li style="text-align:center; padding:20px; color:#666">Fridge is empty</li>';
            return;
        }

        items.forEach(item => {
            const li = document.createElement('li');
            li.className = 'inventory-item';
            const statusClass = item.status.toLowerCase() === 'fresh' ? 'status-fresh' : 'status-rotten';

            li.innerHTML = `
                <div class="item-icon">
                    <img src="${item.image || '/static/placeholder.png'}" onerror="this.src='https://via.placeholder.com/40'">
                </div>
                <div class="item-details">
                    <span class="item-name">${item.name}</span>
                    <span class="item-meta">Added: ${new Date(item.added_at).toLocaleDateString()}</span>
                </div>
                <div class="${statusClass} status-indicator" style="margin-right: 10px;">
                    ${item.status}
                </div>
                <button class="btn-delete" onclick="deleteItem(${item.id})">
                    <i class="fas fa-trash"></i>
                </button>
            `;
            list.appendChild(li);
        });

        updateStats(items);

    } catch (e) {
        console.error("Fetch error", e);
    }
}

async function deleteItem(id) {
    if (!confirm("Remove this item?")) return;
    await fetch(`/api/inventory/${id}`, { method: 'DELETE' });
    fetchInventory();
}

function updateStats(items) {
    const fresh = items.filter(i => i.status.toLowerCase() === 'fresh').length;
    const rotten = items.filter(i => i.status.toLowerCase() === 'rotten').length;

    document.getElementById('count-fresh').innerText = fresh;
    document.getElementById('count-rotten').innerText = rotten;
}

// ============================================
// Notifications & Polling
// ============================================

async function fetchAlerts() {
    try {
        const response = await fetch('/api/alerts');
        const alerts = await response.json();

        const list = document.getElementById('alerts-list');
        list.innerHTML = '';

        if (alerts.length === 0) {
            list.innerHTML = '<li class="inventory-item" style="text-align:center; color:#666">System Normal</li>';
            return;
        }

        // Show recently added alert as toast if it's new
        const latestInfo = alerts[0];
        // In a real app we track IDs to not repeat toasts, 
        // for now we rely on the user seeing the toast once.

        alerts.slice(0, 5).forEach(alert => {
            const li = document.createElement('li');
            li.className = 'inventory-item';
            li.style.borderLeft = `3px solid ${alert.level === 'danger' ? '#f87171' : '#4ade80'}`;
            li.innerHTML = `
                <div class="item-details">
                    <span class="item-name">${alert.title}</span>
                    <span class="item-meta">${alert.message}</span>
                </div>
                <span class="item-meta">${new Date(alert.timestamp).toLocaleTimeString()}</span>
            `;
            list.appendChild(li);
        });

    } catch (e) { console.error(e); }
}

function showToast(title, message, isDanger = false) {
    const container = document.getElementById('toast-container');
    const toast = document.createElement('div');
    toast.className = `toast ${isDanger ? 'toast-danger' : ''}`;
    toast.innerHTML = `
        <div class="toast-title">${title}</div>
        <div class="toast-body">${message}</div>
    `;
    container.appendChild(toast);

    setTimeout(() => {
        toast.style.opacity = '0';
        setTimeout(() => toast.remove(), 300);
    }, 4000);
}

// ============================================
// Initialization
// ============================================

// Poll for updates
setInterval(() => {
    fetchAlerts();
    // In a real app, we'd also poll for "Live Feed" image updates
}, 5000);

// Fetch initial data
document.addEventListener('DOMContentLoaded', () => {
    fetchInventory(); // Also updates stats
    fetchAlerts();
});
