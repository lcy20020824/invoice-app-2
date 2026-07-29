/**
 * 发票数据提取工具 - 前端交互逻辑（支持批量上传）
 */

// ========== 状态管理 ==========
let currentFiles = [];
let invoicesData = [];
let selectedInvoiceIndex = -1;

// ========== DOM 元素 ==========
const dropZone = document.getElementById("drop-zone");
const fileInput = document.getElementById("file-input");
const uploadBtn = document.getElementById("upload-btn");
const uploadSection = document.getElementById("upload-section");
const loadingSection = document.getElementById("loading-section");
const errorSection = document.getElementById("error-section");
const errorMessage = document.getElementById("error-message");
const resultSection = document.getElementById("result-section");
const batchListSection = document.getElementById("batch-list-section");
const batchInvoiceCards = document.getElementById("batch-invoice-cards");
const batchCount = document.getElementById("batch-count");
const invoicePreview = document.getElementById("invoice-preview");
const itemsTbody = document.getElementById("items-tbody");
const noItemsMsg = document.getElementById("no-items-msg");

// ========== 事件监听 ==========

uploadBtn.addEventListener("click", () => fileInput.click());

fileInput.addEventListener("change", (e) => {
    if (e.target.files.length > 0) {
        handleFiles(e.target.files);
    }
});

dropZone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropZone.classList.add("drag-over");
});

dropZone.addEventListener("dragleave", () => {
    dropZone.classList.remove("drag-over");
});

dropZone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropZone.classList.remove("drag-over");
    if (e.dataTransfer.files.length > 0) {
        handleFiles(e.dataTransfer.files);
    }
});

dropZone.addEventListener("click", (e) => {
    if (e.target !== uploadBtn && !uploadBtn.contains(e.target)) {
        fileInput.click();
    }
});

// ========== 核心逻辑 ==========

/**
 * 处理用户选择的文件（支持多文件）
 */
function handleFiles(files) {
    const allowedExts = [".pdf", ".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif"];
    const validFiles = [];
    const errors = [];

    for (const file of files) {
        const ext = "." + file.name.split(".").pop().toLowerCase();
        if (!allowedExts.includes(ext)) {
            errors.push(`${file.name}: 不支持的文件类型 ${ext}`);
            continue;
        }
        if (file.size > 10 * 1024 * 1024) {
            errors.push(`${file.name}: 文件大小超过 10MB`);
            continue;
        }
        validFiles.push(file);
    }

    if (errors.length > 0 && validFiles.length === 0) {
        showError(errors.join("\n"));
        return;
    }

    currentFiles = validFiles;

    // 预览第一个文件
    if (validFiles.length > 0) {
        showPreview(validFiles[0]);
    }

    uploadBatch(validFiles);
}

/**
 * 显示文件预览
 */
function showPreview(file) {
    const url = URL.createObjectURL(file);
    const existingIframe = document.getElementById("pdf-preview-iframe");
    if (existingIframe) existingIframe.remove();

    if (file.type === "application/pdf") {
        invoicePreview.classList.add("hidden");
        const iframe = document.createElement("iframe");
        iframe.id = "pdf-preview-iframe";
        iframe.src = url;
        iframe.className = "w-full rounded-lg border border-gray-200";
        iframe.style.height = "500px";
        const previewContainer = invoicePreview.parentElement;
        previewContainer.insertBefore(iframe, invoicePreview.nextSibling);
    } else {
        invoicePreview.classList.remove("hidden");
        invoicePreview.src = url;
    }
}

/**
 * 批量上传文件到服务器
 */
async function uploadBatch(files) {
    showLoading();

    const formData = new FormData();
    for (const file of files) {
        formData.append("files", file);
    }

    try {
        const response = await fetch("/api/upload-batch", {
            method: "POST",
            body: formData,
        });

        if (!response.ok) {
            const err = await response.json();
            throw new Error(err.detail || `服务器错误 (${response.status})`);
        }

        const result = await response.json();
        if (!result.success && result.total === 0) {
            throw new Error("批量解析失败，未提取到任何发票数据");
        }

        invoicesData = result.data || [];

        // 显示部分错误
        if (result.errors && result.errors.length > 0) {
            showPartialErrors(result.errors);
        }

        if (invoicesData.length === 0) {
            throw new Error("未解析出任何发票数据");
        }

        renderBatchList(invoicesData);
        selectInvoice(0);
        showBatchResult();

    } catch (error) {
        showError(error.message);
    }
}

/**
 * 渲染批量发票列表
 */
function renderBatchList(invoices) {
    batchInvoiceCards.innerHTML = "";
    batchCount.textContent = invoices.length;

    invoices.forEach((inv, index) => {
        const card = document.createElement("div");
        card.className = "border rounded-lg p-3 cursor-pointer hover:bg-blue-50 transition-colors flex items-center justify-between";
        card.dataset.index = index;
        card.addEventListener("click", () => selectInvoice(index));

        const hasError = !!inv.error;
        const invoiceNumber = inv.invoice_number || (hasError ? "解析失败" : "未知");
        const sourceFile = inv._source_file || "";
        const pageInfo = inv._page ? ` (第${inv._page}页)` : "";

        card.innerHTML = `
            <div class="flex items-center gap-3">
                <span class="w-8 h-8 rounded-full flex items-center justify-center text-sm font-bold
                    ${hasError ? 'bg-red-100 text-red-600' : 'bg-blue-100 text-blue-600'}">
                    ${index + 1}
                </span>
                <div>
                    <p class="font-medium text-gray-900 text-sm">
                        ${hasError ? escHtml(inv.error) : `发票号码: ${escHtml(invoiceNumber)}`}
                    </p>
                    <p class="text-xs text-gray-500">${escHtml(sourceFile)}${pageInfo}</p>
                </div>
            </div>
            <span class="text-xs px-2 py-1 rounded-full
                ${hasError ? 'bg-red-50 text-red-600' : 'bg-green-50 text-green-600'}">
                ${hasError ? '失败' : '成功'}
            </span>
        `;
        batchInvoiceCards.appendChild(card);
    });
}

/**
 * 选中一张发票进行编辑
 */
function selectInvoice(index) {
    // 先同步当前编辑的数据
    syncSelectedInvoice();

    selectedInvoiceIndex = index;
    const invoice = invoicesData[index];

    // 高亮选中的卡片
    const cards = batchInvoiceCards.querySelectorAll("div[data-index]");
    cards.forEach((card, i) => {
        if (i === index) {
            card.classList.add("border-blue-400", "bg-blue-50");
        } else {
            card.classList.remove("border-blue-400", "bg-blue-50");
        }
    });

    // 同步汇总表格高亮
    const summaryRows = document.querySelectorAll("#summary-tbody tr");
    summaryRows.forEach((row, i) => {
        row.classList.toggle("bg-blue-50", i === index);
    });

    // 更新来源指示器
    const indicator = document.getElementById("source-file-indicator");
    if (indicator && invoice) {
        const sourceFile = invoice._source_file || "";
        const pageInfo = invoice._page ? ` 第${invoice._page}页` : "";
        indicator.textContent = `来源: ${sourceFile}${pageInfo}`;
    }

    populateForm(invoice);
}

/**
 * 将当前编辑的表单数据同步回 invoicesData
 */
function syncSelectedInvoice() {
    if (selectedInvoiceIndex < 0 || selectedInvoiceIndex >= invoicesData.length) return;
    const inv = invoicesData[selectedInvoiceIndex];

    const fields = [
        "invoice_type", "invoice_code", "invoice_number", "invoice_date",
        "buyer_name", "buyer_tax_id", "buyer_address", "buyer_bank",
        "seller_name", "seller_tax_id", "seller_address", "seller_bank",
        "total_amount", "total_tax", "grand_total", "grand_total_cn",
        "remarks", "payee", "reviewer", "drawer",
    ];

    for (const field of fields) {
        const el = document.getElementById(`field-${field}`);
        if (el) inv[field] = el.textContent.trim();
    }

    inv.items = collectItems();
}

/**
 * 将发票数据填充到可编辑表单中
 */
function populateForm(data) {
    const fields = [
        "invoice_type", "invoice_code", "invoice_number", "invoice_date",
        "buyer_name", "buyer_tax_id", "buyer_address", "buyer_bank",
        "seller_name", "seller_tax_id", "seller_address", "seller_bank",
        "total_amount", "total_tax", "grand_total", "grand_total_cn",
        "remarks", "payee", "reviewer", "drawer",
    ];

    for (const field of fields) {
        const el = document.getElementById(`field-${field}`);
        if (el) el.textContent = data[field] || "";
    }

    renderItems(data.items || []);
}

/**
 * 渲染货物明细表格
 */
function renderItems(items) {
    itemsTbody.innerHTML = "";

    if (items.length === 0) {
        noItemsMsg.classList.remove("hidden");
        return;
    }

    noItemsMsg.classList.add("hidden");

    items.forEach((item, index) => {
        const tr = document.createElement("tr");
        tr.className = "border-b border-gray-100 hover:bg-gray-50/50 transition-colors";
        tr.dataset.index = index;
        tr.innerHTML = `
            <td class="py-2 px-3">
                <div contenteditable="true" data-item-field="name"
                     class="text-sm outline-none hover:bg-blue-50 focus:bg-amber-50 focus:shadow-[0_0_0_2px_#F59E0B] rounded px-1 py-0.5 transition-all">${escHtml(item.name || "")}</div>
            </td>
            <td class="py-2 px-3">
                <div contenteditable="true" data-item-field="spec"
                     class="text-sm outline-none hover:bg-blue-50 focus:bg-amber-50 focus:shadow-[0_0_0_2px_#F59E0B] rounded px-1 py-0.5 transition-all">${escHtml(item.spec || "")}</div>
            </td>
            <td class="py-2 px-3">
                <div contenteditable="true" data-item-field="unit"
                     class="text-sm outline-none hover:bg-blue-50 focus:bg-amber-50 focus:shadow-[0_0_0_2px_#F59E0B] rounded px-1 py-0.5 transition-all">${escHtml(item.unit || "")}</div>
            </td>
            <td class="py-2 px-3">
                <div contenteditable="true" data-item-field="quantity"
                     class="text-sm text-right outline-none hover:bg-blue-50 focus:bg-amber-50 focus:shadow-[0_0_0_2px_#F59E0B] rounded px-1 py-0.5 transition-all font-mono">${escHtml(formatNum(item.quantity))}</div>
            </td>
            <td class="py-2 px-3">
                <div contenteditable="true" data-item-field="unit_price"
                     class="text-sm text-right outline-none hover:bg-blue-50 focus:bg-amber-50 focus:shadow-[0_0_0_2px_#F59E0B] rounded px-1 py-0.5 transition-all font-mono">${escHtml(formatNum(item.unit_price))}</div>
            </td>
            <td class="py-2 px-3">
                <div contenteditable="true" data-item-field="amount"
                     class="text-sm text-right outline-none hover:bg-blue-50 focus:bg-amber-50 focus:shadow-[0_0_0_2px_#F59E0B] rounded px-1 py-0.5 transition-all font-mono text-green-700">${escHtml(formatNum(item.amount))}</div>
            </td>
            <td class="py-2 px-3">
                <div contenteditable="true" data-item-field="tax_rate"
                     class="text-sm text-center outline-none hover:bg-blue-50 focus:bg-amber-50 focus:shadow-[0_0_0_2px_#F59E0B] rounded px-1 py-0.5 transition-all">${escHtml(item.tax_rate || "")}</div>
            </td>
            <td class="py-2 px-3">
                <div contenteditable="true" data-item-field="tax_amount"
                     class="text-sm text-right outline-none hover:bg-blue-50 focus:bg-amber-50 focus:shadow-[0_0_0_2px_#F59E0B] rounded px-1 py-0.5 transition-all font-mono text-green-700">${escHtml(formatNum(item.tax_amount))}</div>
            </td>
            <td class="py-2 px-3 text-center">
                <button onclick="deleteItemRow(this)"
                        class="text-red-400 hover:text-red-600 hover:bg-red-50 rounded p-1 transition-colors"
                        title="删除此行">
                    <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                              d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"/>
                    </svg>
                </button>
            </td>
        `;
        itemsTbody.appendChild(tr);
    });
}

function addItemRow() {
    const items = collectItems();
    items.push({
        name: "", spec: "", unit: "", quantity: "",
        unit_price: "", amount: "", tax_rate: "", tax_amount: ""
    });
    syncSelectedInvoice();
    renderItems(items);
}

function deleteItemRow(btn) {
    const tr = btn.closest("tr");
    tr.style.opacity = "0";
    tr.style.transform = "translateX(20px)";
    tr.style.transition = "all 0.2s ease";
    setTimeout(() => {
        tr.remove();
        syncSelectedInvoice();
        if (itemsTbody.children.length === 0) {
            noItemsMsg.classList.remove("hidden");
        }
    }, 200);
}

/**
 * 收集当前表单中的明细数据
 */
function collectItems() {
    const items = [];
    const rows = itemsTbody.querySelectorAll("tr");

    rows.forEach((row) => {
        const item = {};
        const cells = row.querySelectorAll("[data-item-field]");
        cells.forEach((cell) => {
            item[cell.dataset.itemField] = cell.textContent.trim();
        });
        const allFields = ["name", "spec", "unit", "quantity", "unit_price", "amount", "tax_rate", "tax_amount"];
        for (const f of allFields) {
            if (!(f in item)) item[f] = "";
        }
        items.push(item);
    });

    return items;
}

/**
 * 批量下载 Excel（所有发票）
 */
async function downloadBatchExcel() {
    syncSelectedInvoice();

    try {
        const formData = new FormData();
        formData.append("data", JSON.stringify(invoicesData));

        const response = await fetch("/api/export", {
            method: "POST",
            body: formData,
        });

        if (!response.ok) {
            const err = await response.json();
            throw new Error(err.detail || "导出失败");
        }

        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `发票批量导出_${invoicesData.length}张.xlsx`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);

    } catch (error) {
        alert("下载失败: " + error.message);
    }
}

/**
 * 下载当前选中的单张发票 Excel
 */
async function downloadExcel() {
    // 批量模式下，主下载按钮导出全部
    if (invoicesData.length > 1) {
        return downloadBatchExcel();
    }

    syncSelectedInvoice();

    let data;
    if (selectedInvoiceIndex >= 0 && selectedInvoiceIndex < invoicesData.length) {
        data = [invoicesData[selectedInvoiceIndex]];
    } else {
        data = [collectData()];
    }

    try {
        const formData = new FormData();
        formData.append("data", JSON.stringify(data));

        const response = await fetch("/api/export", {
            method: "POST",
            body: formData,
        });

        if (!response.ok) {
            const err = await response.json();
            throw new Error(err.detail || "导出失败");
        }

        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        const invoiceNumber = data[0].invoice_number || "unknown";
        a.download = `发票数据_${invoiceNumber}.xlsx`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);

    } catch (error) {
        alert("下载失败: " + error.message);
    }
}

/**
 * 兼容旧的 collectData（用于无批量状态的单文件模式）
 */
function collectData() {
    const data = {};
    const fields = [
        "invoice_type", "invoice_code", "invoice_number", "invoice_date",
        "buyer_name", "buyer_tax_id", "buyer_address", "buyer_bank",
        "seller_name", "seller_tax_id", "seller_address", "seller_bank",
        "total_amount", "total_tax", "grand_total", "grand_total_cn",
        "remarks", "payee", "reviewer", "drawer",
    ];

    for (const field of fields) {
        const el = document.getElementById(`field-${field}`);
        if (el) data[field] = el.textContent.trim();
    }

    data.items = collectItems();
    return data;
}

// ========== UI 状态切换 ==========

function showLoading() {
    uploadSection.classList.add("hidden");
    errorSection.classList.add("hidden");
    resultSection.classList.add("hidden");
    batchListSection.classList.add("hidden");
    loadingSection.classList.remove("hidden");
    window.scrollTo({ top: 0, behavior: "smooth" });
}

function showError(message) {
    loadingSection.classList.add("hidden");
    resultSection.classList.add("hidden");
    batchListSection.classList.add("hidden");
    uploadSection.classList.remove("hidden");
    errorSection.classList.remove("hidden");
    errorMessage.textContent = message;
}

function showBatchResult() {
    loadingSection.classList.add("hidden");
    errorSection.classList.add("hidden");
    uploadSection.classList.remove("hidden");
    uploadSection.classList.add("opacity-60");
    batchListSection.classList.remove("hidden");
    resultSection.classList.remove("hidden");
    resultSection.classList.add("fade-in");

    // 渲染汇总表格
    renderSummary(invoicesData);

    resultSection.scrollIntoView({ behavior: "smooth" });
}

/**
 * 渲染汇总概览表格（多张发票时显示）
 */
function renderSummary(invoices) {
    const summarySection = document.getElementById("summary-section");
    const summaryTbody = document.getElementById("summary-tbody");
    if (!summarySection || !summaryTbody) return;

    if (invoices.length <= 1) {
        summarySection.classList.add("hidden");
        return;
    }

    summarySection.classList.remove("hidden");
    summaryTbody.innerHTML = "";

    invoices.forEach((inv, index) => {
        const hasError = !!inv.error;
        const num = inv.invoice_number || "—";
        const date = inv.invoice_date || "—";
        const buyer = inv.buyer_name || "—";
        const seller = inv.seller_name || "—";
        const total = inv.grand_total ? formatNum(inv.grand_total) : "—";
        const type = inv.invoice_type || "—";

        const tr = document.createElement("tr");
        tr.className = `border-b border-gray-50 cursor-pointer hover:bg-blue-50/60 transition-colors ${index === selectedInvoiceIndex ? 'bg-blue-50' : ''}`;
        tr.addEventListener("click", () => selectInvoice(index));

        tr.innerHTML = `
            <td class="py-2.5 px-3 text-gray-500 text-xs">${index + 1}</td>
            <td class="py-2.5 px-3 font-medium text-gray-800">${escHtml(num)}</td>
            <td class="py-2.5 px-3 text-gray-600">${escHtml(type)}</td>
            <td class="py-2.5 px-3 text-gray-600">${escHtml(date)}</td>
            <td class="py-2.5 px-3 text-gray-600 max-w-[140px] truncate">${escHtml(buyer)}</td>
            <td class="py-2.5 px-3 text-gray-600 max-w-[140px] truncate">${escHtml(seller)}</td>
            <td class="py-2.5 px-3 text-right font-mono font-semibold text-blue-700">${escHtml(total)}</td>
            <td class="py-2.5 px-3 text-center">
                <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium
                    ${hasError ? 'bg-red-50 text-red-600' : 'bg-green-50 text-green-600'}">
                    ${hasError ? '<span class="w-1.5 h-1.5 rounded-full bg-red-400"></span>失败' : '<span class="w-1.5 h-1.5 rounded-full bg-green-400"></span>成功'}
                </span>
            </td>
        `;
        summaryTbody.appendChild(tr);
    });
}

function resetApp() {
    currentFiles = [];
    invoicesData = [];
    selectedInvoiceIndex = -1;

    errorSection.classList.add("hidden");
    resultSection.classList.add("hidden");
    batchListSection.classList.add("hidden");
    const summarySection = document.getElementById("summary-section");
    if (summarySection) summarySection.classList.add("hidden");
    uploadSection.classList.remove("hidden");
    uploadSection.classList.remove("opacity-60");
    fileInput.value = "";
    invoicePreview.src = "";
    const iframe = document.getElementById("pdf-preview-iframe");
    if (iframe) iframe.remove();
    invoicePreview.classList.remove("hidden");
    itemsTbody.innerHTML = "";
    noItemsMsg.classList.add("hidden");
}

function showPartialErrors(errors) {
    const msgs = errors.slice(0, 3).map(e => `${e.file}: ${e.error}`).join("; ");
    console.warn("部分文件解析失败:", errors);
    // 非阻塞提示
}

// ========== 工具函数 ==========

function escHtml(str) {
    if (!str) return "";
    const div = document.createElement("div");
    div.textContent = str;
    return div.innerHTML;
}

function formatNum(val) {
    if (val === null || val === undefined || val === "") return "";
    const num = parseFloat(val);
    if (isNaN(num)) return val;
    return num.toFixed(2);
}
