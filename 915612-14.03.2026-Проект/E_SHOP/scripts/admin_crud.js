function escapeAdminHtml(value) {
    return String(value ?? "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;");
}

function adminEmptyValue() {
    return '<span class="admin-muted">—</span>';
}

function adminText(value) {
    if (value === null || value === undefined || value === "") {
        return adminEmptyValue();
    }
    return escapeAdminHtml(value);
}

function adminNumber(value) {
    if (value === null || value === undefined || value === "") {
        return adminEmptyValue();
    }
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed.toLocaleString("ru-RU") : escapeAdminHtml(value);
}

function adminCurrency(value) {
    if (value === null || value === undefined || value === "") {
        return adminEmptyValue();
    }
    const parsed = Number(value);
    if (!Number.isFinite(parsed)) {
        return escapeAdminHtml(value);
    }
    return `${parsed.toLocaleString("ru-RU", { minimumFractionDigits: 0, maximumFractionDigits: 2 })} ₽`;
}

function adminDate(value) {
    if (!value) {
        return adminEmptyValue();
    }
    const raw = String(value);
    const candidate = raw.includes("T") ? raw : raw.replace(" ", "T");
    const parsed = new Date(candidate);
    if (Number.isNaN(parsed.getTime())) {
        return escapeAdminHtml(raw);
    }
    return parsed.toLocaleDateString("ru-RU");
}

function adminDateTime(value) {
    if (!value) {
        return adminEmptyValue();
    }
    const raw = String(value);
    const candidate = raw.includes("T") ? raw : raw.replace(" ", "T");
    const parsed = new Date(candidate);
    if (Number.isNaN(parsed.getTime())) {
        return escapeAdminHtml(raw);
    }
    const hasTime = raw.includes(":");
    return hasTime ? parsed.toLocaleString("ru-RU") : parsed.toLocaleDateString("ru-RU");
}

function adminImage(url, alt, className = "admin-thumb") {
    if (!url) {
        return '<div class="admin-thumb admin-thumb--placeholder">Нет фото</div>';
    }
    return `<img class="${escapeAdminHtml(className)}" src="${escapeAdminHtml(url)}" alt="${escapeAdminHtml(alt || "Изображение")}">`;
}

function adminStatusBadge(status) {
    if (!status) {
        return adminEmptyValue();
    }
    const slug = String(status).toLowerCase().replaceAll(/\s+/g, "-");
    return `<span class="admin-badge admin-badge--status admin-badge--${escapeAdminHtml(slug)}">${escapeAdminHtml(status)}</span>`;
}

function adminEntityButton(entity, id, label, secondaryText = "") {
    const meta = secondaryText ? `<span>${escapeAdminHtml(secondaryText)}</span>` : "";
    return `
        <button type="button" class="admin-entity-link" data-admin-open-entity="${escapeAdminHtml(entity)}" data-admin-open-id="${escapeAdminHtml(id)}">
            <strong>${escapeAdminHtml(label)}</strong>
            ${meta}
        </button>
    `;
}

function adminFieldGrid(fields) {
    return `
        <div class="admin-field-grid">
            ${fields
                .map(
                    (field) => `
                        <div class="admin-field-card">
                            <span class="admin-field-label">${escapeAdminHtml(field.label)}</span>
                            <div class="admin-field-value">${field.value ?? adminEmptyValue()}</div>
                        </div>
                    `
                )
                .join("")}
        </div>
    `;
}

function adminTableCard({ title, subtitle = "", columns, rows, emptyText = "Нет данных" }) {
    const body = rows.length
        ? `
            <table class="admin-mini-table">
                <thead>
                    <tr>${columns.map((column) => `<th>${escapeAdminHtml(column.label)}</th>`).join("")}</tr>
                </thead>
                <tbody>
                    ${rows
                        .map(
                            (row) => `
                                <tr>
                                    ${columns.map((column) => `<td>${column.render(row)}</td>`).join("")}
                                </tr>
                            `
                        )
                        .join("")}
                </tbody>
            </table>
        `
        : `<div class="admin-empty-state admin-empty-state--inner">${escapeAdminHtml(emptyText)}</div>`;
    return `
        <section class="admin-detail-card">
            <div class="admin-detail-card__header">
                <div>
                    <h3>${escapeAdminHtml(title)}</h3>
                    ${subtitle ? `<p>${escapeAdminHtml(subtitle)}</p>` : ""}
                </div>
            </div>
            ${body}
        </section>
    `;
}

function adminInfoCard({ title, body, actions = "" }) {
    return `
        <section class="admin-detail-card">
            <div class="admin-detail-card__header">
                <div>
                    <h3>${escapeAdminHtml(title)}</h3>
                </div>
            </div>
            <div class="admin-detail-card__body">${body}</div>
            ${actions ? `<div class="admin-detail-card__actions">${actions}</div>` : ""}
        </section>
    `;
}

function showAdminToast(message, type = "info") {
    let stack = document.getElementById("adminToastStack");
    if (!stack) {
        stack = document.createElement("div");
        stack.id = "adminToastStack";
        stack.className = "admin-toast-stack";
        document.body.appendChild(stack);
    }

    const toast = document.createElement("div");
    toast.className = `admin-toast admin-toast--${type}`;
    toast.textContent = message;
    stack.appendChild(toast);

    requestAnimationFrame(() => toast.classList.add("is-visible"));
    window.setTimeout(() => {
        toast.classList.remove("is-visible");
        window.setTimeout(() => toast.remove(), 180);
    }, 2600);
}

function debounceAdmin(fn, delay) {
    let timerId = 0;
    return (...args) => {
        window.clearTimeout(timerId);
        timerId = window.setTimeout(() => fn(...args), delay);
    };
}

const AdminCrudUtils = {
    escapeHtml: escapeAdminHtml,
    text: adminText,
    number: adminNumber,
    currency: adminCurrency,
    date: adminDate,
    dateTime: adminDateTime,
    image: adminImage,
    statusBadge: adminStatusBadge,
    entityButton: adminEntityButton,
    fieldGrid: adminFieldGrid,
    tableCard: adminTableCard,
    infoCard: adminInfoCard,
};

window.AdminCrudUtils = AdminCrudUtils;

function createAdminCrud(config) {
    const section = document.querySelector(`[data-admin-section="${config.entity}"]`);
    const table = section?.querySelector(`#${config.tableId}`);
    const tbody = table?.querySelector("tbody");
    const form = section?.querySelector(`#${config.formId}`);
    const modal = section?.querySelector(`#${config.modalId}`);
    const formTitle = section?.querySelector(`#${config.formTitleId}`);
    const addButton = section?.querySelector(`#${config.addButtonId}`);
    const editButton = section?.querySelector(`#${config.editButtonId}`);
    const deleteButton = section?.querySelector(`#${config.deleteButtonId}`);

    if (!section || !table || !tbody || !form || !modal || !formTitle || !addButton || !editButton || !deleteButton) {
        return;
    }

    const hiddenId = form.querySelector('input[name="id"]');
    const toolbar = document.createElement("div");
    toolbar.className = "admin-toolbar";
    toolbar.innerHTML = `
        <div class="admin-toolbar__search">
            <label class="admin-toolbar__label" for="${escapeAdminHtml(config.entity)}-search">Поиск</label>
            <input id="${escapeAdminHtml(config.entity)}-search" class="admin-search-input" type="search" placeholder="${escapeAdminHtml(config.searchPlaceholder || "Поиск по записям")}">
        </div>
        <div class="admin-toolbar__meta">
            <div class="admin-toolbar__summary">Загрузка…</div>
        </div>
        <div class="admin-toolbar__settings">
            <label class="admin-toolbar__label" for="${escapeAdminHtml(config.entity)}-pagesize">Строк на странице</label>
            <select id="${escapeAdminHtml(config.entity)}-pagesize" class="admin-page-size-select">
                <option value="10">10</option>
                <option value="25" selected>25</option>
                <option value="50">50</option>
                <option value="100">100</option>
            </select>
        </div>
    `;
    section.querySelector(".sticky-header")?.insertAdjacentElement("afterend", toolbar);

    const pagination = document.createElement("div");
    pagination.className = "admin-pagination";
    pagination.innerHTML = `
        <button type="button" class="admin-pagination__button" data-action="prev">Назад</button>
        <div class="admin-pagination__status"></div>
        <button type="button" class="admin-pagination__button" data-action="next">Вперёд</button>
    `;
    section.querySelector(".admin-table-shell")?.insertAdjacentElement("afterend", pagination);

    const detailOverlay = document.createElement("div");
    detailOverlay.className = "admin-detail-overlay";
    detailOverlay.innerHTML = `
        <aside class="admin-detail-drawer">
            <div class="admin-detail-drawer__header">
                <div>
                    <p class="admin-detail-drawer__eyebrow">Карточка записи</p>
                    <h2 class="admin-detail-drawer__title">${escapeAdminHtml(config.detailTitle || config.sectionTitle || "Подробности")}</h2>
                </div>
                <button type="button" class="admin-icon-button" data-detail-close aria-label="Закрыть карточку">×</button>
            </div>
            <div class="admin-detail-drawer__content"></div>
        </aside>
    `;
    section.appendChild(detailOverlay);

    const searchInput = toolbar.querySelector(".admin-search-input");
    const pageSizeSelect = toolbar.querySelector(".admin-page-size-select");
    const summaryNode = toolbar.querySelector(".admin-toolbar__summary");
    const paginationStatus = pagination.querySelector(".admin-pagination__status");
    const prevButton = pagination.querySelector('[data-action="prev"]');
    const nextButton = pagination.querySelector('[data-action="next"]');
    const detailContent = detailOverlay.querySelector(".admin-detail-drawer__content");
    const detailTitle = detailOverlay.querySelector(".admin-detail-drawer__title");
    const submitButton = form.querySelector('button[type="submit"]');

    const state = {
        page: 1,
        pageSize: config.pageSize || 25,
        search: "",
        selectedIds: [],
        items: [],
        pagination: null,
        relationPickers: new Map(),
        loadToken: 0,
    };
    pageSizeSelect.value = String(state.pageSize);

    function updateButtons() {
        editButton.disabled = state.selectedIds.length !== 1;
        deleteButton.disabled = state.selectedIds.length === 0;
    }

    function clearSelection() {
        state.selectedIds = [];
        tbody.querySelectorAll("tr").forEach((row) => row.classList.remove("is-selected"));
        updateButtons();
    }

    function closeDetail() {
        detailOverlay.classList.remove("is-open");
        detailContent.innerHTML = "";
    }

    function openDetail() {
        detailOverlay.classList.add("is-open");
    }

    function closeModal() {
        modal.classList.remove("is-open");
        form.reset();
        if (hiddenId) {
            hiddenId.value = "";
        }
        state.relationPickers.forEach((picker) => picker.clear());
        config.onClose?.(form);
    }

    function openModal(isEdit) {
        formTitle.textContent = isEdit ? (config.editTitle || `Редактирование: ${config.sectionTitleSingular || "запись"}`) : (config.addTitle || `Новая запись: ${config.sectionTitleSingular || "запись"}`);
        modal.classList.add("is-open");
    }

    function renderPaginationMeta() {
        const meta = state.pagination;
        if (!meta) {
            paginationStatus.textContent = "";
            return;
        }
        const total = meta.total || 0;
        const start = total ? (meta.page - 1) * meta.pageSize + 1 : 0;
        const end = total ? Math.min(meta.page * meta.pageSize, total) : 0;
        summaryNode.textContent = total ? `Показаны ${start}-${end} из ${total} записей` : "По запросу ничего не найдено";
        paginationStatus.textContent = `Страница ${meta.page} из ${meta.totalPages}`;
        prevButton.disabled = !meta.hasPrev;
        nextButton.disabled = !meta.hasNext;
    }

    function renderRows(items) {
        tbody.innerHTML = "";

        if (!items.length) {
            tbody.innerHTML = `
                <tr>
                    <td colspan="${config.columns.length}" class="admin-empty-state">
                        ${escapeAdminHtml(config.emptyStateText || "Записи не найдены")}
                    </td>
                </tr>
            `;
            return;
        }

        items.forEach((item) => {
            const row = document.createElement("tr");
            row.dataset.id = item.id;
            row.innerHTML = config.columns
                .map((column) => {
                    const content = column.render ? column.render(item, AdminCrudUtils) : adminText(item[column.key]);
                    const className = column.className ? ` class="${escapeAdminHtml(column.className)}"` : "";
                    return `<td${className}>${content}</td>`;
                })
                .join("");
            tbody.appendChild(row);
        });
    }

    async function fetchJson(url, options = undefined) {
        const response = await fetch(url, options);
        const payload = await response.json();
        if (!response.ok || payload.success === false) {
            throw new Error(payload.message || "Не удалось выполнить запрос.");
        }
        return payload;
    }

    async function loadRows() {
        const currentToken = ++state.loadToken;
        tbody.innerHTML = `<tr><td colspan="${config.columns.length}" class="admin-empty-state">Загрузка…</td></tr>`;
        try {
            const url = typeof config.listUrl === "function" ? config.listUrl(state) : config.listUrl;
            const payload = await fetchJson(url);
            if (currentToken !== state.loadToken) {
                return;
            }
            state.items = Array.isArray(payload.items) ? payload.items : [];
            state.pagination = payload.pagination || {
                page: state.page,
                pageSize: state.pageSize,
                total: state.items.length,
                totalPages: 1,
                hasPrev: false,
                hasNext: false,
            };
            state.page = state.pagination.page;
            state.pageSize = state.pagination.pageSize;
            pageSizeSelect.value = String(state.pageSize);
            renderRows(state.items);
            renderPaginationMeta();
            clearSelection();
            await config.afterLoad?.({ items: state.items, payload, state, utils: AdminCrudUtils });

            const pending = window.__ADMIN_PENDING_DETAIL;
            if (pending && pending.entity === config.entity) {
                window.__ADMIN_PENDING_DETAIL = null;
                await openDetailById(pending.id);
            }
        } catch (error) {
            tbody.innerHTML = `<tr><td colspan="${config.columns.length}" class="admin-empty-state">${escapeAdminHtml(error.message)}</td></tr>`;
            summaryNode.textContent = "Ошибка загрузки";
            paginationStatus.textContent = "";
            showAdminToast(error.message, "error");
        }
    }

    function selectRow(row, preserveOthers = true) {
        const rowId = Number(row.dataset.id);
        if (!preserveOthers) {
            clearSelection();
        }

        if (state.selectedIds.includes(rowId)) {
            state.selectedIds = state.selectedIds.filter((value) => value !== rowId);
            row.classList.remove("is-selected");
        } else {
            state.selectedIds.push(rowId);
            row.classList.add("is-selected");
        }
        updateButtons();
    }

    async function openDetailById(id) {
        try {
            const payload = await fetchJson(typeof config.detailUrl === "function" ? config.detailUrl(id) : config.detailUrl + id);
            const item = payload.item || payload;
            detailTitle.textContent = config.detailTitleFormatter ? config.detailTitleFormatter(item) : `${config.sectionTitleSingular || "Запись"} #${item.id}`;
            detailContent.innerHTML = config.renderDetail
                ? config.renderDetail(item, payload.related || {}, AdminCrudUtils)
                : AdminCrudUtils.infoCard({
                      title: `${config.sectionTitleSingular || "Запись"} #${item.id}`,
                      body: AdminCrudUtils.fieldGrid(
                          Object.entries(item).map(([key, value]) => ({
                              label: key,
                              value: adminText(value),
                          }))
                      ),
                  });
            openDetail();
        } catch (error) {
            showAdminToast(error.message, "error");
        }
    }

    async function loadOptionItems(field, params = {}) {
        const searchParams = new URLSearchParams();
        searchParams.set("limit", String(field.limit || 8));
        Object.entries(params).forEach(([key, value]) => {
            if (value !== undefined && value !== null && value !== "") {
                searchParams.set(key, String(value));
            }
        });
        const payload = await fetchJson(`/admin-api/options/${field.optionType}?${searchParams.toString()}`);
        return Array.isArray(payload.items) ? payload.items : [];
    }

    function buildRelationPickers() {
        (config.relationFields || []).forEach((field) => {
            const originalInput = form.querySelector(`[name="${field.name}"]`);
            if (!originalInput) {
                return;
            }

            const existingLabel = section.querySelector(`label[for="${originalInput.id}"]`);
            const selectId = `${config.entity}-${field.name}-select`;
            const initialValue = originalInput.value;
            const select = document.createElement("select");
            select.id = selectId;
            select.name = field.name;
            select.required = field.required !== false;
            originalInput.replaceWith(select);

            if (existingLabel) {
                existingLabel.setAttribute("for", selectId);
            }

            async function loadOptions(selectedId = "") {
                const params = typeof field.getParams === "function" ? field.getParams(form, {}) : {};
                const items = await loadOptionItems(field, { ...params, limit: field.limit || 1000 });
                const emptyLabel = field.emptyLabel || "Выберите значение";
                select.innerHTML = [`<option value="">${escapeAdminHtml(emptyLabel)}</option>`]
                    .concat(
                        items.map(
                            (option) => `<option value="${escapeAdminHtml(option.id)}">${escapeAdminHtml(option.label)}${option.subtitle ? ` (${escapeAdminHtml(option.subtitle)})` : ""}</option>`
                        )
                    )
                    .join("");
                if (selectedId) {
                    select.value = String(selectedId);
                }
            }

            state.relationPickers.set(field.name, {
                visibleInput: select,
                getValue: () => select.value,
                clear: () => {
                    select.value = "";
                },
                hydrate: async (id) => {
                    await loadOptions(id);
                },
                setSelected: (option) => {
                    select.value = option?.id ? String(option.id) : "";
                },
            });

            loadOptions(initialValue).catch((error) => {
                showAdminToast(error.message, "error");
            });
        });
    }

    buildRelationPickers();
    const addressSuggestions = null;

    async function prepareFormForEdit(item, payload) {
        (config.fieldNames || []).forEach((fieldName) => {
            if (state.relationPickers.has(fieldName)) {
                return;
            }
            const input = form.querySelector(`[name="${fieldName}"]`);
            if (!input || input.type === "file") {
                return;
            }
            input.value = item[fieldName] ?? "";
        });

        await Promise.all(
            [...state.relationPickers.entries()].map(async ([fieldName, picker]) => {
                const selectedId = item[fieldName];
                await picker.hydrate(selectedId);
            })
        );

        await config.onEdit?.(item, payload, form, AdminCrudUtils);
        await addressSuggestions?.load();
    }

    addButton.addEventListener("click", async () => {
        form.reset();
        if (hiddenId) {
            hiddenId.value = "";
        }
        state.relationPickers.forEach((picker) => picker.clear());
        await config.onAdd?.(form, AdminCrudUtils);
        await addressSuggestions?.load();
        openModal(false);
    });

    editButton.addEventListener("click", async () => {
        if (state.selectedIds.length !== 1) {
            return;
        }
        try {
            const payload = await fetchJson(typeof config.detailUrl === "function" ? config.detailUrl(state.selectedIds[0]) : config.detailUrl + state.selectedIds[0]);
            const item = payload.item || payload;
            if (hiddenId) {
                hiddenId.value = item.id;
            }
            await prepareFormForEdit(item, payload);
            openModal(true);
        } catch (error) {
            showAdminToast(error.message, "error");
        }
    });

    deleteButton.addEventListener("click", async () => {
        if (!state.selectedIds.length) {
            return;
        }
        if (!window.confirm(`Удалить выбранные записи (${state.selectedIds.length})?`)) {
            return;
        }
        const formData = new FormData();
        formData.append("action", config.deleteAction);
        formData.append("ids", state.selectedIds.join(","));
        try {
            const payload = await fetchJson(config.daoUrl, { method: "POST", body: formData });
            showAdminToast(payload.message || "Записи удалены.", "success");
            await loadRows();
            closeDetail();
        } catch (error) {
            showAdminToast(error.message, "error");
        }
    });

    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        for (const relation of config.relationFields || []) {
            const picker = state.relationPickers.get(relation.name);
            if (relation.required !== false && !picker?.getValue()) {
                showAdminToast(`Выберите значение для поля «${relation.label || relation.name}».`, "error");
                picker?.visibleInput.focus();
                return;
            }
        }

        const formData = new FormData(form);
        const isEdit = Boolean(formData.get("id"));
        formData.append("action", isEdit ? config.updateAction : config.addAction);
        submitButton.disabled = true;
        try {
            await config.beforeSubmit?.(formData, isEdit, form, AdminCrudUtils);
            const payload = await fetchJson(config.daoUrl, { method: "POST", body: formData });
            showAdminToast(payload.message || "Изменения сохранены.", "success");
            closeModal();
            await loadRows();
        } catch (error) {
            showAdminToast(error.message, "error");
        } finally {
            submitButton.disabled = false;
        }
    });

    tbody.addEventListener("click", (event) => {
        const entityTarget = event.target.closest("[data-admin-open-entity][data-admin-open-id]");
        if (entityTarget) {
            event.preventDefault();
            event.stopPropagation();
            window.AdminPanel?.openEntity?.(entityTarget.dataset.adminOpenEntity, Number(entityTarget.dataset.adminOpenId));
            return;
        }

        const row = event.target.closest("tr");
        if (!row || !row.dataset.id) {
            return;
        }
        selectRow(row, !event.ctrlKey && !event.metaKey ? state.selectedIds.length === 0 || row.classList.contains("is-selected") : true);
    });

    tbody.addEventListener("dblclick", async (event) => {
        const row = event.target.closest("tr");
        if (!row || !row.dataset.id) {
            return;
        }
        await openDetailById(Number(row.dataset.id));
    });

    searchInput.addEventListener(
        "input",
        debounceAdmin(() => {
            state.search = searchInput.value.trim();
            state.page = 1;
            loadRows();
        }, 220)
    );

    pageSizeSelect.addEventListener("change", () => {
        state.pageSize = Number(pageSizeSelect.value);
        state.page = 1;
        loadRows();
    });

    prevButton.addEventListener("click", () => {
        if (!state.pagination?.hasPrev) {
            return;
        }
        state.page -= 1;
        loadRows();
    });

    nextButton.addEventListener("click", () => {
        if (!state.pagination?.hasNext) {
            return;
        }
        state.page += 1;
        loadRows();
    });

    section.addEventListener("click", (event) => {
        const entityTarget = event.target.closest("[data-admin-open-entity][data-admin-open-id]");
        if (entityTarget) {
            event.preventDefault();
            window.AdminPanel?.openEntity?.(entityTarget.dataset.adminOpenEntity, Number(entityTarget.dataset.adminOpenId));
        }
    });

    modal.querySelectorAll("[data-modal-close]").forEach((button) => {
        button.addEventListener("click", closeModal);
    });

    modal.addEventListener("click", (event) => {
        if (event.target === modal) {
            closeModal();
        }
    });

    detailOverlay.querySelector("[data-detail-close]").addEventListener("click", closeDetail);
    detailOverlay.addEventListener("click", (event) => {
        if (event.target === detailOverlay) {
            closeDetail();
        }
    });

    window.__ADMIN_PENDING_DETAIL = window.__ADMIN_PENDING_DETAIL || null;

    loadRows().catch((error) => {
        showAdminToast(error.message, "error");
    });
    updateButtons();
}

window.createAdminCrud = createAdminCrud;
