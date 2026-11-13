/**
 * FridgeASSIST 2.0 — Modernized Safe Client Controller
 * - Eradicates innerHTML interpolation to prevent XSS (FA-06).
 * - Implements two-step Scan & Confirm workflow (FA-07, BR-01).
 * - User Authentication & Session Management (JWT, Refresh, Multi-tenant households).
 * - Automated Needs-Review Ingestion from IoT Fridge Camera.
 * - Alert Center & Native Web Browser Push Notification integration.
 */

// Global State
let currentScanId = null;
let currentProposal = null;
let currentProposals = [];
let currentScanMode = 'produce'; // 'produce', 'shelf', 'package'
let currentHouseholdId = 'demo-household';
let currentHouseholdName = 'Demo Household';
let currentUser = null;
let allInventoryItems = [];
let currentLocationFilter = 'all';

// ============================================
// Auth & Session Management
// ============================================

function getAuthToken() {
    return localStorage.getItem('fa_access_token');
}

function getRefreshToken() {
    return localStorage.getItem('fa_refresh_token');
}

function setAuthSession(data) {
    if (data.access_token) localStorage.setItem('fa_access_token', data.access_token);
    if (data.refresh_token) localStorage.setItem('fa_refresh_token', data.refresh_token);
    if (data.user) {
        currentUser = data.user;
        localStorage.setItem('fa_user', JSON.stringify(data.user));
    }
    if (data.household) {
        currentHouseholdId = data.household.id;
        currentHouseholdName = data.household.name;
        localStorage.setItem('fa_household_id', currentHouseholdId);
        localStorage.setItem('fa_household_name', currentHouseholdName);
    }
    updateAuthUI();
}

function clearAuthSession() {
    localStorage.removeItem('fa_access_token');
    localStorage.removeItem('fa_refresh_token');
    localStorage.removeItem('fa_user');
    currentUser = null;
    currentHouseholdId = 'demo-household';
    currentHouseholdName = 'Demo Household';
    updateAuthUI();
}

function getRequestHeaders(includeContentType = false) {
    const headers = {};
    const token = getAuthToken();
    if (token) {
        headers['Authorization'] = `Bearer ${token}`;
    }
    headers['X-Household-Id'] = currentHouseholdId;
    if (includeContentType) {
        headers['Content-Type'] = 'application/json';
    }
    return headers;
}

async function initAuth() {
    const savedHhId = localStorage.getItem('fa_household_id');
    const savedHhName = localStorage.getItem('fa_household_name');
    if (savedHhId) currentHouseholdId = savedHhId;
    if (savedHhName) currentHouseholdName = savedHhName;

    const token = getAuthToken();
    if (token) {
        try {
            const resp = await fetch('/api/v1/auth/me', { headers: getRequestHeaders() });
            if (resp.ok) {
                const me = await resp.json();
                currentUser = me.user;
                if (me.active_household) {
                    currentHouseholdId = me.active_household.id;
                    currentHouseholdName = me.active_household.name;
                }
            } else if (resp.status === 401) {
                // Attempt refresh
                const ref = getRefreshToken();
                if (ref) {
                    const refResp = await fetch('/api/v1/auth/refresh', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ refresh_token: ref })
                    });
                    if (refResp.ok) {
                        const refData = await refResp.json();
                        setAuthSession(refData);
                    } else {
                        clearAuthSession();
                    }
                }
            }
        } catch (e) {
            console.warn('Auth check skipped:', e);
        }
    }
    updateAuthUI();
}

function updateAuthUI() {
    const hhNameEl = document.getElementById('current-hh-name');
    if (hhNameEl) hhNameEl.textContent = currentHouseholdName;

    const userBtn = document.getElementById('btn-user-profile');
    if (userBtn) {
        if (currentUser) {
            userBtn.style.borderColor = '#00f260';
            userBtn.title = `Logged in as ${currentUser.display_name}`;
        } else {
            userBtn.style.borderColor = 'rgba(255,255,255,0.12)';
            userBtn.title = 'Sign In / Account';
        }
    }
}

// ============================================
// Auth Modal Handlers
// ============================================

function openAuthModal() {
    const modal = document.getElementById('auth-modal');
    modal.classList.add('active');

    const profileView = document.getElementById('auth-view-profile');
    const formsView = document.getElementById('auth-view-forms');
    const titleEl = document.getElementById('auth-modal-title');

    if (currentUser) {
        titleEl.textContent = 'My Profile';
        profileView.style.display = 'block';
        formsView.style.display = 'none';

        document.getElementById('prof-display-name').textContent = currentUser.display_name;
        document.getElementById('prof-email').textContent = currentUser.email;
        populateHouseholdSelect();
    } else {
        titleEl.textContent = 'Account Sign In';
        profileView.style.display = 'none';
        formsView.style.display = 'block';
        switchAuthTab('login');
    }
}

function closeAuthModal() {
    document.getElementById('auth-modal').classList.remove('active');
}

function switchAuthTab(tab) {
    const tabLogin = document.getElementById('tab-btn-login');
    const tabSignup = document.getElementById('tab-btn-signup');
    const formLogin = document.getElementById('form-login');
    const formSignup = document.getElementById('form-signup');

    if (tab === 'login') {
        tabLogin.classList.add('active');
        tabSignup.classList.remove('active');
        formLogin.style.display = 'block';
        formSignup.style.display = 'none';
    } else {
        tabSignup.classList.add('active');
        tabLogin.classList.remove('active');
        formSignup.style.display = 'block';
        formLogin.style.display = 'none';
    }
}

async function handleLogin(e) {
    e.preventDefault();
    const email = document.getElementById('login-email').value.trim();
    const password = document.getElementById('login-password').value;

    try {
        const resp = await fetch('/api/v1/auth/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email, password })
        });
        if (!resp.ok) {
            const err = await resp.json();
            throw new Error(err.detail || 'Login failed');
        }
        const data = await resp.json();
        setAuthSession(data);
        closeAuthModal();
        showToast('Welcome back!', `Signed in as ${data.user.display_name}`);
        fetchInventory();
        fetchAlerts();
        fetchPendingProposals();
    } catch (err) {
        showToast('Login Failed', err.message, true);
    }
}

async function handleSignup(e) {
    e.preventDefault();
    const display_name = document.getElementById('signup-name').value.trim();
    const email = document.getElementById('signup-email').value.trim();
    const password = document.getElementById('signup-password').value;
    const household_name = document.getElementById('signup-household').value.trim() || undefined;

    try {
        const resp = await fetch('/api/v1/auth/register', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ display_name, email, password, household_name })
        });
        if (!resp.ok) {
            const err = await resp.json();
            throw new Error(err.detail || 'Signup failed');
        }
        const data = await resp.json();
        setAuthSession(data);
        closeAuthModal();
        showToast('Account Created!', `Welcome to FridgeASSIST, ${display_name}!`);
        fetchInventory();
        fetchAlerts();
    } catch (err) {
        showToast('Signup Failed', err.message, true);
    }
}

function logoutUser() {
    clearAuthSession();
    closeAuthModal();
    showToast('Logged Out', 'Switched to Demo Kitchen.');
    fetchInventory();
    fetchAlerts();
}

async function populateHouseholdSelect() {
    const sel = document.getElementById('user-household-select');
    sel.replaceChildren();

    try {
        const resp = await fetch('/api/v1/households', { headers: getRequestHeaders() });
        if (resp.ok) {
            const list = await resp.json();
            list.forEach(hh => {
                const opt = document.createElement('option');
                opt.value = hh.id;
                opt.textContent = hh.name;
                if (hh.id === currentHouseholdId) opt.selected = true;
                sel.appendChild(opt);
            });
        }
    } catch (e) {
        console.error('Error fetching households:', e);
    }
}

function handleHouseholdChange(newId) {
    const sel = document.getElementById('user-household-select');
    const selectedText = sel.options[sel.selectedIndex].text;
    currentHouseholdId = newId;
    currentHouseholdName = selectedText;
    localStorage.setItem('fa_household_id', currentHouseholdId);
    localStorage.setItem('fa_household_name', currentHouseholdName);
    updateAuthUI();
    showToast('Kitchen Switched', `Active kitchen set to ${selectedText}`);
    fetchInventory();
    fetchAlerts();
    fetchPendingProposals();
}

// ============================================
// Household Modal
// ============================================

function openHouseholdModal() {
    const modal = document.getElementById('household-modal');
    modal.classList.add('active');
    renderHouseholdList();
}

function closeHouseholdModal() {
    document.getElementById('household-modal').classList.remove('active');
}

async function renderHouseholdList() {
    const container = document.getElementById('household-list-container');
    container.replaceChildren();

    try {
        const resp = await fetch('/api/v1/households', { headers: getRequestHeaders() });
        let list = [];
        if (resp.ok) {
            list = await resp.json();
        }

        if (list.length === 0) {
            list = [{ id: 'demo-household', name: 'Demo Household' }];
        }

        list.forEach(hh => {
            const div = document.createElement('div');
            div.className = 'glass-panel';
            div.style.padding = '10px 14px';
            div.style.borderRadius = '8px';
            div.style.marginBottom = '8px';
            div.style.display = 'flex';
            div.style.alignItems = 'center';
            div.style.justifyContent = 'space-between';
            div.style.cursor = 'pointer';

            const nameSpan = document.createElement('span');
            nameSpan.style.fontWeight = '600';
            nameSpan.textContent = hh.name;
            div.appendChild(nameSpan);

            if (hh.id === currentHouseholdId) {
                const activeTag = document.createElement('span');
                activeTag.className = 'status-indicator status-fresh';
                activeTag.style.padding = '2px 8px';
                activeTag.style.fontSize = '0.7rem';
                activeTag.textContent = 'ACTIVE';
                div.appendChild(activeTag);
            } else {
                const switchBtn = document.createElement('button');
                switchBtn.className = 'btn-sync';
                switchBtn.textContent = 'Switch';
                switchBtn.onclick = (e) => {
                    e.stopPropagation();
                    currentHouseholdId = hh.id;
                    currentHouseholdName = hh.name;
                    localStorage.setItem('fa_household_id', currentHouseholdId);
                    localStorage.setItem('fa_household_name', currentHouseholdName);
                    updateAuthUI();
                    closeHouseholdModal();
                    showToast('Kitchen Switched', `Active kitchen: ${hh.name}`);
                    fetchInventory();
                    fetchAlerts();
                    fetchPendingProposals();
                };
                div.appendChild(switchBtn);
            }
            container.appendChild(div);
        });
    } catch (e) {
        console.error('Error rendering households:', e);
    }
}

async function createNewHousehold() {
    const input = document.getElementById('new-hh-name');
    const name = input.value.trim();
    if (!name) return;

    try {
        const resp = await fetch('/api/v1/households', {
            method: 'POST',
            headers: getRequestHeaders(true),
            body: JSON.stringify({ name })
        });
        if (resp.ok) {
            const data = await resp.json();
            currentHouseholdId = data.id;
            currentHouseholdName = data.name;
            localStorage.setItem('fa_household_id', currentHouseholdId);
            localStorage.setItem('fa_household_name', currentHouseholdName);
            input.value = '';
            updateAuthUI();
            closeHouseholdModal();
            showToast('Kitchen Created', `Switched to ${name}`);
            fetchInventory();
            fetchAlerts();
        } else {
            const err = await resp.json();
            showToast('Failed to Create Kitchen', err.detail || 'Sign in required.', true);
        }
    } catch (e) {
        showToast('Error', e.message, true);
    }
}

// ============================================
// Navigation & Tab Management
// ============================================

function switchTab(tabName) {
    document.querySelectorAll('main').forEach(el => el.style.display = 'none');
    const targetTab = document.getElementById(`tab-${tabName}`);
    if (targetTab) {
        targetTab.style.display = 'block';
    }

    document.querySelectorAll('.bottom-nav .nav-item').forEach(el => el.classList.remove('active'));
    if (window.event && window.event.currentTarget) {
        window.event.currentTarget.classList.add('active');
    }

    if (tabName === 'inventory') {
        fetchInventory();
    }
}

// ============================================
// Scan Modal & Two-Step Workflow (Phone Cam)
// ============================================

// ============================================
// Scan Modal, Modes & Ingestion Workflows
// ============================================

function switchScanMode(mode) {
    currentScanMode = mode;
    ['produce', 'shelf', 'package'].forEach(m => {
        const tab = document.getElementById(`scan-tab-${m}`);
        if (tab) {
            if (m === mode) tab.classList.add('active');
            else tab.classList.remove('active');
        }
    });

    const produceShelfSec = document.getElementById('section-produce-shelf');
    const packagedSec = document.getElementById('section-packaged');
    const subtitle = document.getElementById('produce-shelf-desc');
    const placeholderText = document.getElementById('upload-placeholder-text');

    if (mode === 'package') {
        if (produceShelfSec) produceShelfSec.style.display = 'none';
        if (packagedSec) packagedSec.style.display = 'block';
    } else {
        if (produceShelfSec) produceShelfSec.style.display = 'block';
        if (packagedSec) packagedSec.style.display = 'none';

        if (mode === 'shelf') {
            if (subtitle) subtitle.textContent = 'Wide-angle fridge shelf view — auto-crops all items';
            if (placeholderText) placeholderText.textContent = 'Snap or Upload Wide Fridge Shelf Photo';
        } else {
            if (subtitle) subtitle.textContent = 'AI-powered single produce & freshness detection';
            if (placeholderText) placeholderText.textContent = 'Tap to Upload or Snap Item Photo';
        }
    }
    resetModal();
}

function openScanModal() {
    const modal = document.getElementById('scan-modal');
    modal.classList.add('active');
    switchScanMode('produce');
}

function closeScanModal() {
    const modal = document.getElementById('scan-modal');
    modal.classList.remove('active');
    resetModal();
}

function resetModal() {
    const previewImg = document.getElementById('preview-img');
    if (previewImg) {
        previewImg.style.display = 'none';
        previewImg.src = '';
    }

    const placeholder = document.getElementById('upload-placeholder');
    if (placeholder) placeholder.style.display = 'block';

    const analysisRes = document.getElementById('analysis-result');
    if (analysisRes) analysisRes.style.display = 'none';

    const shelfRes = document.getElementById('shelf-analysis-result');
    if (shelfRes) shelfRes.style.display = 'none';

    const btnAnalyze = document.getElementById('btn-analyze');
    if (btnAnalyze) {
        btnAnalyze.style.display = 'inline-flex';
        btnAnalyze.textContent = currentScanMode === 'shelf' ? 'Select Shelf Photo' : 'Select Photo';
        btnAnalyze.disabled = false;
    }

    const btnSave = document.getElementById('btn-save');
    if (btnSave) {
        btnSave.style.display = 'none';
        btnSave.disabled = false;
        btnSave.textContent = 'Confirm & Add';
    }

    const fileInput = document.getElementById('file-input');
    if (fileInput) fileInput.value = '';

    const barcodeInput = document.getElementById('barcode-file-input');
    if (barcodeInput) barcodeInput.value = '';

    const ocrInput = document.getElementById('ocr-file-input');
    if (ocrInput) ocrInput.value = '';

    const pkgOcrInfo = document.getElementById('pkg-ocr-info');
    if (pkgOcrInfo) {
        pkgOcrInfo.style.display = 'none';
        pkgOcrInfo.textContent = '';
    }

    currentScanId = null;
    currentProposal = null;
    currentProposals = [];
}

async function handleFileSelect(input) {
    if (input.files && input.files[0]) {
        const file = input.files[0];

        const previewImg = document.getElementById('preview-img');
        const objectUrl = URL.createObjectURL(file);
        previewImg.src = objectUrl;
        previewImg.style.display = 'block';
        document.getElementById('upload-placeholder').style.display = 'none';

        await scanAndPropose(file);
    }
}

async function scanAndPropose(file) {
    const btn = document.getElementById('btn-analyze');
    btn.textContent = currentScanMode === 'shelf' ? 'Detecting Shelf Items...' : 'Scanning Produce...';
    btn.disabled = true;

    const formData = new FormData();
    formData.append('file', file);
    formData.append('household_id', currentHouseholdId);
    formData.append('mode', currentScanMode === 'shelf' ? 'shelf' : 'single');

    try {
        const response = await fetch('/api/v1/scans', {
            method: 'POST',
            headers: getRequestHeaders(),
            body: formData
        });

        if (!response.ok) {
            const err = await response.json();
            throw new Error(err.detail || 'Scan failed');
        }

        const data = await response.json();
        currentScanId = data.scan_id;
        currentProposals = data.proposals || [];

        if (currentProposals.length === 0) {
            throw new Error('No items identified in the image. Try another angle or lighting.');
        }

        if (currentProposals.length > 1 || currentScanMode === 'shelf') {
            // Render multi-item shelf cards
            renderShelfProposals(currentProposals);
        } else {
            // Single proposal presentation
            currentProposal = currentProposals[0];
            const badge = document.getElementById('pred-badge');
            const formattedStatus = currentProposal.visual_status.replace('_', ' ').toUpperCase();
            badge.textContent = formattedStatus;

            let statusClass = 'status-fresh';
            if (currentProposal.visual_status === 'looks_spoiled') {
                statusClass = 'status-rotten';
            } else if (currentProposal.visual_status === 'not_sure') {
                statusClass = 'status-warning';
            }
            badge.className = `status-indicator ${statusClass}`;

            const confBadge = document.getElementById('conf-badge');
            if (confBadge) {
                confBadge.textContent = `CONFIDENCE: ${currentProposal.confidence_word.toUpperCase()} (${Math.round(currentProposal.confidence * 100)}%)`;
            }

            document.getElementById('prop-name').value = currentProposal.name;
            document.getElementById('prop-location').value = currentProposal.location || 'fridge';
            document.getElementById('prop-qty').value = currentProposal.quantity || 1;
            document.getElementById('prop-expiry').value = currentProposal.suggested_expiry || '';

            const recEl = document.getElementById('pred-rec');
            recEl.textContent = currentProposal.notes || `Estimated shelf life: ${currentProposal.shelf_life_days} days in fridge.`;

            document.getElementById('analysis-result').style.display = 'block';
            document.getElementById('shelf-analysis-result').style.display = 'none';
        }

        btn.style.display = 'none';
        document.getElementById('btn-save').style.display = 'inline-flex';

    } catch (e) {
        console.error('Scan error:', e);
        showToast('Scan Error', e.message || 'Unable to scan item.', true);
        resetModal();
    } finally {
        btn.textContent = currentScanMode === 'shelf' ? 'Select Shelf Photo' : 'Select Photo';
        btn.disabled = false;
    }
}

function renderShelfProposals(proposals) {
    const shelfBox = document.getElementById('shelf-analysis-result');
    const container = document.getElementById('shelf-items-list');
    const countEl = document.getElementById('shelf-count-text');

    countEl.textContent = `Detected ${proposals.length} Items on Shelf`;
    while (container.firstChild) {
        container.removeChild(container.firstChild);
    }

    proposals.forEach((prop, idx) => {
        const card = document.createElement('div');
        card.className = 'shelf-item-card';
        card.id = `shelf-card-${idx}`;

        // Header Row: Checkbox + Name + Status Tag
        const header = document.createElement('div');
        header.className = 'shelf-item-card-header';

        const leftGroup = document.createElement('div');
        leftGroup.style.display = 'flex';
        leftGroup.style.alignItems = 'center';
        leftGroup.style.gap = '8px';
        leftGroup.style.flex = '1';

        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.checked = true;
        checkbox.id = `shelf-chk-${idx}`;
        checkbox.style.cursor = 'pointer';
        leftGroup.appendChild(checkbox);

        const nameInput = document.createElement('input');
        nameInput.type = 'text';
        nameInput.value = prop.name;
        nameInput.id = `shelf-name-${idx}`;
        nameInput.style.cssText = 'background: rgba(0,0,0,0.3); border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 4px 8px; color: white; font-weight: 600; font-size: 0.85rem; width: 140px;';
        leftGroup.appendChild(nameInput);

        header.appendChild(leftGroup);

        const statusTag = document.createElement('span');
        let statusClass = 'status-fresh';
        if (prop.visual_status === 'looks_spoiled') statusClass = 'status-rotten';
        else if (prop.visual_status === 'not_sure') statusClass = 'status-warning';
        statusTag.className = `status-indicator ${statusClass}`;
        statusTag.style.padding = '2px 8px';
        statusTag.style.fontSize = '0.7rem';
        statusTag.textContent = prop.visual_status.replace('_', ' ').toUpperCase();
        header.appendChild(statusTag);

        card.appendChild(header);

        // Inputs Row: Location + Qty + Expiration Date
        const inputsRow = document.createElement('div');
        inputsRow.className = 'shelf-item-inputs';

        const locSelect = document.createElement('select');
        locSelect.id = `shelf-loc-${idx}`;
        locSelect.style.cssText = 'background: #1e293b; border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 4px 6px; color: white; font-size: 0.78rem;';
        ['fridge', 'pantry', 'freezer'].forEach(loc => {
            const opt = document.createElement('option');
            opt.value = loc;
            opt.textContent = loc.charAt(0).toUpperCase() + loc.slice(1);
            if (loc === (prop.location || 'fridge')) opt.selected = true;
            locSelect.appendChild(opt);
        });
        inputsRow.appendChild(locSelect);

        const qtyInput = document.createElement('input');
        qtyInput.type = 'number';
        qtyInput.min = '0.5';
        qtyInput.step = '0.5';
        qtyInput.value = prop.quantity || 1;
        qtyInput.id = `shelf-qty-${idx}`;
        qtyInput.style.cssText = 'background: rgba(0,0,0,0.3); border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 4px 6px; color: white; font-size: 0.78rem; text-align: center;';
        inputsRow.appendChild(qtyInput);

        const expInput = document.createElement('input');
        expInput.type = 'date';
        expInput.value = prop.suggested_expiry || '';
        expInput.id = `shelf-exp-${idx}`;
        expInput.style.cssText = 'background: rgba(0,0,0,0.3); border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 4px 6px; color: white; font-size: 0.78rem;';
        inputsRow.appendChild(expInput);

        card.appendChild(inputsRow);
        container.appendChild(card);
    });

    document.getElementById('analysis-result').style.display = 'none';
    shelfBox.style.display = 'block';
}

async function confirmScanProposal() {
    if (!currentScanId) return;

    const btnConfirm = document.getElementById('btn-save');
    btnConfirm.disabled = true;
    btnConfirm.textContent = 'Confirming...';

    let itemsToConfirm = [];

    if (currentProposals.length > 1 || currentScanMode === 'shelf') {
        // Multi-Item Shelf confirmation
        currentProposals.forEach((prop, idx) => {
            const chk = document.getElementById(`shelf-chk-${idx}`);
            if (chk && chk.checked) {
                const nameVal = document.getElementById(`shelf-name-${idx}`).value.trim() || prop.name;
                const locVal = document.getElementById(`shelf-loc-${idx}`).value;
                const qtyVal = parseFloat(document.getElementById(`shelf-qty-${idx}`).value) || 1.0;
                const expVal = document.getElementById(`shelf-exp-${idx}`).value;

                itemsToConfirm.push({
                    name: nameVal,
                    location: locVal,
                    quantity: qtyVal,
                    unit: prop.unit || 'item',
                    visual_status: prop.visual_status,
                    expiration_date: expVal,
                    notes: prop.notes
                });
            }
        });

        if (itemsToConfirm.length === 0) {
            showToast('No Items Selected', 'Please check at least one detected shelf item to add.', true);
            btnConfirm.disabled = false;
            btnConfirm.textContent = 'Confirm & Add';
            return;
        }
    } else {
        // Single Produce Item confirmation
        if (!currentProposal) return;
        const confirmedName = document.getElementById('prop-name').value.trim() || currentProposal.name;
        const confirmedLocation = document.getElementById('prop-location').value;
        const confirmedQty = parseFloat(document.getElementById('prop-qty').value) || 1.0;
        const confirmedExpiry = document.getElementById('prop-expiry').value;

        itemsToConfirm.push({
            name: confirmedName,
            location: confirmedLocation,
            quantity: confirmedQty,
            unit: currentProposal.unit || 'item',
            visual_status: currentProposal.visual_status,
            expiration_date: confirmedExpiry,
            notes: currentProposal.notes
        });
    }

    const payload = {
        household_id: currentHouseholdId,
        items: itemsToConfirm
    };

    try {
        const response = await fetch(`/api/v1/scans/${currentScanId}/confirm`, {
            method: 'POST',
            headers: getRequestHeaders(true),
            body: JSON.stringify(payload)
        });

        if (!response.ok) {
            const err = await response.json();
            throw new Error(err.detail || 'Confirmation failed');
        }

        const resData = await response.json();
        closeScanModal();
        showToast('Inventory Updated', `Added ${resData.item_count} items to ${currentHouseholdName}!`);
        await fetchInventory();
        await fetchAlerts();

    } catch (e) {
        console.error('Confirmation error:', e);
        showToast('Confirmation Failed', e.message || 'Failed to save items', true);
    } finally {
        btnConfirm.disabled = false;
        btnConfirm.textContent = 'Confirm & Add';
    }
}

// ============================================
// Priority 4: Packaged Goods Barcode & OCR Handlers
// ============================================

async function handleBarcodeFile(input) {
    if (!input.files || !input.files[0]) return;
    const file = input.files[0];
    const btnText = document.getElementById('barcode-scan-btn-text');
    btnText.textContent = 'Decoding...';

    const formData = new FormData();
    formData.append('file', file);

    try {
        const resp = await fetch('/api/v1/packages/scan-barcode', {
            method: 'POST',
            headers: getRequestHeaders(),
            body: formData
        });

        if (!resp.ok) {
            const err = await resp.json();
            throw new Error(err.detail || 'Barcode scan failed');
        }

        const data = await resp.json();
        if (data.found) {
            document.getElementById('pkg-barcode').value = data.barcode;
            const p = data.product || {};
            if (p.name) document.getElementById('pkg-name').value = p.name;
            if (p.brand) document.getElementById('pkg-brand').value = p.brand;
            showToast('Barcode Found', `Product: ${p.name || data.barcode}`);
        } else {
            showToast('Barcode Not Detected', data.message || 'Ensure barcode is clear or enter manually.', true);
        }
    } catch (e) {
        showToast('Scan Error', e.message, true);
    } finally {
        btnText.textContent = 'Scan Barcode';
    }
}

async function handleOcrFile(input) {
    if (!input.files || !input.files[0]) return;
    const file = input.files[0];
    const btnText = document.getElementById('ocr-scan-btn-text');
    btnText.textContent = 'Reading OCR...';

    const formData = new FormData();
    formData.append('file', file);

    try {
        const resp = await fetch('/api/v1/packages/scan-expiry-ocr', {
            method: 'POST',
            headers: getRequestHeaders(),
            body: formData
        });

        if (!resp.ok) {
            const err = await resp.json();
            throw new Error(err.detail || 'OCR failed');
        }

        const data = await resp.json();
        const infoEl = document.getElementById('pkg-ocr-info');
        if (data.found && data.date) {
            document.getElementById('pkg-expiry').value = data.date;
            infoEl.style.display = 'block';
            infoEl.textContent = `OCR Detected: ${data.date} (${data.confidence_word || 'High'} confidence) from text: "${data.raw_text}"`;
            showToast('Date Extracted', `Expiration Date: ${data.date}`);
        } else {
            infoEl.style.display = 'block';
            infoEl.textContent = data.raw_text ? `OCR read: "${data.raw_text}" (no date recognized)` : 'No printed date found.';
            showToast('No Date Found', 'Could not parse date stamp. Please enter date manually.', true);
        }
    } catch (e) {
        showToast('OCR Error', e.message, true);
    } finally {
        btnText.textContent = 'Scan Expiry OCR';
    }
}

async function addPackagedItem() {
    const name = document.getElementById('pkg-name').value.trim();
    if (!name) {
        showToast('Missing Name', 'Please provide a product name.', true);
        return;
    }

    const brand = document.getElementById('pkg-brand').value.trim() || null;
    const barcode = document.getElementById('pkg-barcode').value.trim() || null;
    const location = document.getElementById('pkg-location').value;
    const quantity = parseFloat(document.getElementById('pkg-qty').value) || 1.0;
    const expiry = document.getElementById('pkg-expiry').value || null;

    const btn = document.getElementById('btn-pkg-save');
    btn.disabled = true;
    btn.textContent = 'Saving...';

    const payload = {
        household_id: currentHouseholdId,
        name: name,
        brand: brand,
        barcode: barcode,
        location: location,
        quantity: quantity,
        unit: 'item',
        category: 'packaged_goods',
        expiration_date: expiry,
        expiry_source: expiry ? 'package_label' : 'foodkeeper'
    };

    try {
        const resp = await fetch('/api/v1/packages/add', {
            method: 'POST',
            headers: getRequestHeaders(true),
            body: JSON.stringify(payload)
        });

        if (!resp.ok) {
            const err = await resp.json();
            throw new Error(err.detail || 'Failed to add item');
        }

        closeScanModal();
        showToast('Item Added', `${brand ? brand + ' ' : ''}${name} added to your ${location}!`);
        await fetchInventory();
        await fetchAlerts();

        // Reset form
        document.getElementById('pkg-name').value = '';
        document.getElementById('pkg-brand').value = '';
        document.getElementById('pkg-barcode').value = '';
        document.getElementById('pkg-expiry').value = '';
        const infoEl = document.getElementById('pkg-ocr-info');
        if (infoEl) infoEl.style.display = 'none';

    } catch (e) {
        showToast('Error', e.message, true);
    } finally {
        btn.disabled = false;
        btn.textContent = 'Add to Kitchen';
    }
}

// ============================================
// Needs-Review Proposals (IoT Camera Ambiguous Items)
// ============================================

async function fetchPendingProposals() {
    try {
        const resp = await fetch('/api/v1/proposals/pending', { headers: getRequestHeaders() });
        if (!resp.ok) return;

        const proposals = await resp.json();
        const section = document.getElementById('needs-review-section');
        const container = document.getElementById('needs-review-container');

        if (!proposals || proposals.length === 0) {
            section.style.display = 'none';
            container.replaceChildren();
            return;
        }

        section.style.display = 'block';
        container.replaceChildren();

        proposals.forEach(pData => {
            const p = pData.proposals[0];
            if (!p) return;

            const card = document.createElement('div');
            card.style.background = 'rgba(0,0,0,0.25)';
            card.style.border = '1px solid rgba(255,255,255,0.1)';
            card.style.borderRadius = '8px';
            card.style.padding = '12px';
            card.style.marginTop = '10px';

            const headerRow = document.createElement('div');
            headerRow.style.display = 'flex';
            headerRow.style.justifyContent = 'space-between';
            headerRow.style.alignItems = 'center';

            const title = document.createElement('strong');
            title.textContent = `Candidate: ${p.name}`;
            headerRow.appendChild(title);

            const confWord = document.createElement('span');
            confWord.className = 'status-indicator status-warning';
            confWord.style.padding = '2px 8px';
            confWord.style.fontSize = '0.7rem';
            confWord.textContent = p.confidence_word.toUpperCase();
            headerRow.appendChild(confWord);

            card.appendChild(headerRow);

            const desc = document.createElement('p');
            desc.style.fontSize = '0.8rem';
            desc.style.color = 'var(--text-muted)';
            desc.style.marginTop = '4px';
            desc.textContent = `FoodKeeper shelf estimate: ~${p.shelf_life_days} days. Select best match to confirm:`;
            card.appendChild(desc);

            const candDiv = document.createElement('div');
            candDiv.className = 'candidates-list';

            // Candidates
            const candidates = (p.candidates && p.candidates.length > 0) ? p.candidates : [{ class_name: p.name }];
            candidates.slice(0, 4).forEach(cand => {
                const btn = document.createElement('button');
                btn.className = 'candidate-pill';
                const score = cand.probability ? ` (${Math.round(cand.probability * 100)}%)` : '';
                btn.textContent = `${cand.class_name}${score}`;
                btn.onclick = async () => {
                    await confirmPendingScan(pData.scan_id, cand.class_name, p);
                };
                candDiv.appendChild(btn);
            });

            card.appendChild(candDiv);
            container.appendChild(card);
        });
    } catch (e) {
        console.error('Error fetching pending proposals:', e);
    }
}

async function confirmPendingScan(scanId, chosenName, originalProposal) {
    try {
        const payload = {
            household_id: currentHouseholdId,
            items: [
                {
                    name: chosenName,
                    location: originalProposal.location || 'fridge',
                    quantity: originalProposal.quantity || 1.0,
                    unit: originalProposal.unit || 'item',
                    visual_status: originalProposal.visual_status || 'looks_fresh',
                    suggested_expiry: originalProposal.suggested_expiry,
                    notes: `Confirmed by user from fridge camera capture.`
                }
            ]
        };
        const resp = await fetch(`/api/v1/scans/${scanId}/confirm`, {
            method: 'POST',
            headers: getRequestHeaders(true),
            body: JSON.stringify(payload)
        });
        if (resp.ok) {
            showToast('Item Confirmed', `${chosenName} added to fridge!`);
            fetchPendingProposals();
            fetchInventory();
            fetchAlerts();
        } else {
            const err = await resp.json();
            showToast('Confirmation Failed', err.detail || 'Could not confirm item', true);
        }
    } catch (e) {
        showToast('Error', e.message, true);
    }
}

// ============================================
// Watchdog Manual Trigger
// ============================================

async function triggerWatchdogSync() {
    showToast('Running Watchdog...', 'Evaluating shelf lives and spoilage across items.');
    try {
        const resp = await fetch('/api/v1/watchdog/run', {
            method: 'POST',
            headers: getRequestHeaders()
        });
        if (resp.ok) {
            const data = await resp.json();
            showToast('Watchdog Complete', 'Inventory and expiration statuses synced!');
            fetchInventory();
            fetchAlerts();
        }
    } catch (e) {
        console.error('Watchdog error:', e);
    }
}

// ============================================
// Safe DOM Inventory Rendering
// ============================================

function setInventoryLocationFilter(loc) {
    currentLocationFilter = loc;
    document.querySelectorAll('.filter-chip').forEach(c => c.classList.remove('active'));
    const activeChip = document.getElementById(`chip-loc-${loc}`);
    if (activeChip) activeChip.classList.add('active');
    renderInventory();
}

async function fetchInventory() {
    try {
        const response = await fetch('/api/inventory', { headers: getRequestHeaders() });
        allInventoryItems = await response.json();
        renderInventory();
    } catch (e) {
        console.error('Failed to fetch inventory:', e);
    }
}

function renderInventory() {
    const list = document.getElementById('inventory-list');
    list.replaceChildren();

    let filtered = allInventoryItems;
    if (currentLocationFilter !== 'all') {
        filtered = allInventoryItems.filter(i => (i.location || 'fridge').toLowerCase() === currentLocationFilter);
    }

    const badge = document.getElementById('inv-count-badge');
    if (badge) badge.textContent = `${filtered.length} Items`;

    if (!filtered || filtered.length === 0) {
        const emptyLi = document.createElement('li');
        emptyLi.className = 'inventory-item empty-state';
        emptyLi.style.textAlign = 'center';
        emptyLi.style.padding = '20px';
        emptyLi.style.color = '#94a3b8';
        emptyLi.textContent = currentLocationFilter === 'all' 
            ? 'Your fridge is currently empty. Auto-camera or phone scan an item to begin!'
            : `No items found in ${currentLocationFilter}.`;
        list.appendChild(emptyLi);
        updateStats(allInventoryItems);
        return;
    }

    filtered.forEach(item => {
        const li = createInventoryItemElement(item);
        list.appendChild(li);
    });

    updateStats(allInventoryItems);
}

function createInventoryItemElement(item) {
    const li = document.createElement('li');
    li.className = 'inventory-item';

    // Produce Icon
    const iconDiv = document.createElement('div');
    iconDiv.className = 'item-icon';
    const img = document.createElement('img');
    img.src = item.image || '/static/placeholder.png';
    img.alt = 'Produce Icon';
    img.onerror = () => { img.src = 'data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSI0MCIgaGVpZ2h0PSI0MCI+PHJlY3Qgd2lkdGg9IjEwMCUiIGhlaWdodD0iMTAwJSIgZmlsbD0iIzFmMjkzNyIvPjwvc3ZnPg=='; };
    iconDiv.appendChild(img);
    li.appendChild(iconDiv);

    // Item Details
    const detailsDiv = document.createElement('div');
    detailsDiv.className = 'item-details';

    const nameSpan = document.createElement('span');
    nameSpan.className = 'item-name';
    nameSpan.textContent = item.name;
    detailsDiv.appendChild(nameSpan);

    const metaSpan = document.createElement('span');
    metaSpan.className = 'item-meta';
    const dateFormatted = item.added_at ? new Date(item.added_at).toLocaleDateString() : 'Today';
    metaSpan.textContent = `Location: ${item.location || 'fridge'} • Qty: ${item.quantity || 1} • Added: ${dateFormatted}`;
    detailsDiv.appendChild(metaSpan);

    // Expiry / Days Left Badge
    if (item.days_left !== undefined && item.days_left !== null) {
        const expSpan = document.createElement('span');
        if (item.days_left < 0) {
            expSpan.className = 'expiry-tag exp-urgent';
            expSpan.textContent = `Expired ${Math.abs(item.days_left)}d ago`;
        } else if (item.days_left === 0) {
            expSpan.className = 'expiry-tag exp-urgent';
            expSpan.textContent = `Expires Today`;
        } else if (item.days_left <= 2) {
            expSpan.className = 'expiry-tag exp-warning';
            expSpan.textContent = `Use in ${item.days_left}d`;
        } else {
            expSpan.className = 'expiry-tag exp-safe';
            expSpan.textContent = `Fresh (${item.days_left}d left)`;
        }
        detailsDiv.appendChild(expSpan);
    }

    li.appendChild(detailsDiv);

    // Freshness Indicator
    const indicatorDiv = document.createElement('div');
    const isRotten = (item.status || '').toLowerCase().includes('rotten') || (item.status || '').toLowerCase().includes('spoiled');
    const isExpiring = (item.status || '').toLowerCase().includes('expiring');

    if (isRotten) {
        indicatorDiv.className = 'status-indicator status-rotten';
        indicatorDiv.textContent = 'SPOILED';
    } else if (isExpiring) {
        indicatorDiv.className = 'status-indicator status-warning';
        indicatorDiv.textContent = 'USE SOON';
    } else {
        indicatorDiv.className = 'status-indicator status-fresh';
        indicatorDiv.textContent = 'FRESH';
    }
    indicatorDiv.style.marginRight = '8px';
    li.appendChild(indicatorDiv);

    // Delete Button
    const deleteBtn = document.createElement('button');
    deleteBtn.className = 'btn-delete';
    deleteBtn.title = 'Remove item';
    const trashIcon = document.createElement('i');
    trashIcon.className = 'fas fa-trash';
    deleteBtn.appendChild(trashIcon);

    deleteBtn.addEventListener('click', async () => {
        if (confirm(`Remove ${item.name} from your inventory?`)) {
            await deleteItem(item.id);
        }
    });
    li.appendChild(deleteBtn);

    return li;
}

async function deleteItem(id) {
    try {
        await fetch(`/api/inventory/${encodeURIComponent(id)}`, {
            method: 'DELETE',
            headers: getRequestHeaders()
        });
        await fetchInventory();
        await fetchAlerts();
    } catch (e) {
        console.error('Delete failed:', e);
    }
}

function updateStats(items) {
    const freshCount = items.filter(i => {
        const s = (i.status || '').toLowerCase();
        return !s.includes('rotten') && !s.includes('spoiled') && !s.includes('expiring');
    }).length;

    const expiringCount = items.filter(i => {
        const s = (i.status || '').toLowerCase();
        return s.includes('expiring') || (i.days_left !== undefined && i.days_left >= 0 && i.days_left <= 2);
    }).length;

    const actionCount = items.filter(i => {
        const s = (i.status || '').toLowerCase();
        return s.includes('rotten') || s.includes('spoiled') || (i.days_left !== undefined && i.days_left < 0);
    }).length;

    const elFresh = document.getElementById('count-fresh');
    const elExpiring = document.getElementById('count-expiring');
    const elRotten = document.getElementById('count-rotten');
    const elTotal = document.getElementById('count-total');

    if (elFresh) elFresh.textContent = String(freshCount);
    if (elExpiring) elExpiring.textContent = String(expiringCount);
    if (elRotten) elRotten.textContent = String(actionCount);
    if (elTotal) elTotal.textContent = String(items.length);
}

// ============================================
// Safe Alert Notifications & Alert Center
// ============================================

let lastSeenAlertIds = new Set();

async function fetchAlerts() {
    try {
        const response = await fetch('/api/alerts', { headers: getRequestHeaders() });
        const alerts = await response.json();

        // Update Unread Badge Count
        const unreadCount = alerts.length;
        const badge = document.getElementById('unread-alert-badge');
        if (badge) {
            if (unreadCount > 0) {
                badge.textContent = String(unreadCount);
                badge.style.display = 'block';
            } else {
                badge.style.display = 'none';
            }
        }

        // Check for new incoming alerts to trigger mobile browser push
        alerts.forEach(a => {
            if (a.id && !lastSeenAlertIds.has(a.id)) {
                lastSeenAlertIds.add(a.id);
                triggerBrowserNotification(a);
            }
        });

        // Dashboard Recent Alerts (top 4)
        const list = document.getElementById('alerts-list');
        list.replaceChildren();

        if (!alerts || alerts.length === 0) {
            const emptyLi = document.createElement('li');
            emptyLi.className = 'inventory-item empty-state';
            emptyLi.textContent = 'No alerts yet. Everything looks good!';
            list.appendChild(emptyLi);
            return;
        }

        alerts.slice(0, 4).forEach(alert => {
            const li = document.createElement('li');
            li.className = 'inventory-item';
            li.style.borderLeft = `3px solid ${alert.level === 'danger' ? '#f87171' : (alert.level === 'warning' ? '#fbbf24' : '#4ade80')}`;

            const detailsDiv = document.createElement('div');
            detailsDiv.className = 'item-details';

            const titleSpan = document.createElement('span');
            titleSpan.className = 'item-name';
            titleSpan.textContent = alert.title;
            detailsDiv.appendChild(titleSpan);

            const msgSpan = document.createElement('span');
            msgSpan.className = 'item-meta';
            msgSpan.textContent = alert.message;
            detailsDiv.appendChild(msgSpan);

            li.appendChild(detailsDiv);

            const timeSpan = document.createElement('span');
            timeSpan.className = 'item-meta';
            timeSpan.textContent = alert.timestamp ? new Date(alert.timestamp).toLocaleTimeString() : '';
            li.appendChild(timeSpan);

            list.appendChild(li);
        });

    } catch (e) {
        console.error('Failed to fetch alerts:', e);
    }
}

// Alert Center Modal Handlers
function openAlertsModal() {
    document.getElementById('alerts-modal').classList.add('active');
    updatePushToggleUI();
    fetchModalAlerts();
}

function closeAlertsModal() {
    document.getElementById('alerts-modal').classList.remove('active');
}

async function fetchModalAlerts() {
    try {
        const response = await fetch('/api/alerts', { headers: getRequestHeaders() });
        const alerts = await response.json();
        const list = document.getElementById('modal-alerts-list');
        list.replaceChildren();

        if (!alerts || alerts.length === 0) {
            const emptyLi = document.createElement('li');
            emptyLi.className = 'inventory-item empty-state';
            emptyLi.textContent = 'No alerts. Everything in your fridge is fresh!';
            list.appendChild(emptyLi);
            return;
        }

        alerts.forEach(alert => {
            const li = document.createElement('li');
            li.className = 'inventory-item';
            li.style.borderLeft = `3px solid ${alert.level === 'danger' ? '#ff416c' : (alert.level === 'warning' ? '#fbbf24' : '#4facfe')}`;
            li.style.marginBottom = '8px';

            const detailsDiv = document.createElement('div');
            detailsDiv.className = 'item-details';

            const titleSpan = document.createElement('span');
            titleSpan.className = 'item-name';
            titleSpan.textContent = alert.title;
            detailsDiv.appendChild(titleSpan);

            const msgSpan = document.createElement('span');
            msgSpan.className = 'item-meta';
            msgSpan.textContent = alert.message;
            detailsDiv.appendChild(msgSpan);

            li.appendChild(detailsDiv);

            // Ack Button
            if (alert.id) {
                const ackBtn = document.createElement('button');
                ackBtn.className = 'btn-sync';
                ackBtn.textContent = 'Dismiss';
                ackBtn.onclick = async () => {
                    await fetch(`/api/alerts/${encodeURIComponent(alert.id)}/ack`, { method: 'POST', headers: getRequestHeaders() });
                    fetchModalAlerts();
                    fetchAlerts();
                };
                li.appendChild(ackBtn);
            }

            list.appendChild(li);
        });
    } catch (e) {
        console.error('Error fetching modal alerts:', e);
    }
}

async function clearAllAlerts() {
    try {
        await fetch('/api/alerts/clear', { method: 'POST', headers: getRequestHeaders() });
        fetchModalAlerts();
        fetchAlerts();
        showToast('Alerts Cleared', 'All notifications dismissed.');
    } catch (e) {
        console.error('Error clearing alerts:', e);
    }
}

// Browser Push Notification Integration
function updatePushToggleUI() {
    const btn = document.getElementById('btn-push-toggle');
    if (!('Notification' in window)) {
        btn.textContent = 'Unsupported';
        btn.disabled = true;
        return;
    }
    if (Notification.permission === 'granted') {
        btn.textContent = 'Active ✓';
        btn.style.color = '#00f260';
        btn.style.borderColor = '#00f260';
    } else {
        btn.textContent = 'Enable';
    }
}

function requestPushNotificationPermission() {
    if (!('Notification' in window)) {
        alert('This browser does not support desktop or mobile push notifications.');
        return;
    }
    Notification.requestPermission().then(permission => {
        updatePushToggleUI();
        if (permission === 'granted') {
            showToast('Push Notifications Active', 'You will receive notifications for aging and spoiled produce.');
            new Notification('FridgeASSIST Watchdog Active', {
                body: 'Mobile alerts are enabled. We will ping you before your food spoils!',
                icon: 'data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSI0MCIgaGVpZ2h0PSI0MCI+PHJlY3Qgd2lkdGg9IjEwMCUiIGhlaWdodD0iMTAwJSIgZmlsbD0iIzAwZjI2MCIvPjwvc3ZnPg=='
            });
        }
    });
}

function triggerBrowserNotification(alert) {
    if ('Notification' in window && Notification.permission === 'granted') {
        try {
            new Notification(alert.title, {
                body: alert.message,
                icon: 'data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSI0MCIgaGVpZ2h0PSI0MCI+PHJlY3Qgd2lkdGg9IjEwMCUiIGhlaWdodD0iMTAwJSIgZmlsbD0iIzAwZjI2MCIvPjwvc3ZnPg=='
            });
        } catch (e) {
            console.warn('Could not fire notification:', e);
        }
    }
}

function showToast(title, message, isDanger = false) {
    const container = document.getElementById('toast-container');
    if (!container) return;

    const toast = document.createElement('div');
    toast.className = `toast ${isDanger ? 'toast-danger' : ''}`;

    const titleEl = document.createElement('div');
    titleEl.className = 'toast-title';
    titleEl.textContent = title;

    const bodyEl = document.createElement('div');
    bodyEl.className = 'toast-body';
    bodyEl.textContent = message;

    toast.appendChild(titleEl);
    toast.appendChild(bodyEl);
    container.appendChild(toast);

    setTimeout(() => {
        toast.style.opacity = '0';
        setTimeout(() => toast.remove(), 300);
    }, 4000);
}

// ============================================
// Initialization & Polling Loop
// ============================================

document.addEventListener('DOMContentLoaded', async () => {
    await initAuth();
    fetchInventory();
    fetchAlerts();
    fetchPendingProposals();

    // Autonomous polling: refresh every 15 seconds
    setInterval(() => {
        fetchAlerts();
        fetchPendingProposals();
    }, 15000);
});
