const categoriesById = new Map();
let debounceTimer;

function escapeHtml(value) {
    return String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function formatCurrency(value) {
    return `${Number(value || 0).toLocaleString('ru-RU', { minimumFractionDigits: 0, maximumFractionDigits: 2 })} ₽`;
}

function truncateText(value, maxLength = 120) {
    const text = String(value || '').trim();
    if (!text) {
        return 'Описание появится в подробной карточке товара.';
    }
    return text.length > maxLength ? `${text.slice(0, maxLength).trim()}…` : text;
}

function stockLabel(quantity) {
    const count = Number(quantity || 0);
    if (count <= 3) {
        return 'Мало на складе';
    }
    return `В наличии: ${count}`;
}

function stockClass(quantity) {
    return Number(quantity || 0) <= 3 ? 'product__stock product__stock--low' : 'product__stock';
}

function getCategoryName(categoryId) {
    return categoriesById.get(Number(categoryId)) || 'Категория не указана';
}

function setCatalogSummary(products) {
    const resultNode = document.getElementById('catalogResultCount');
    const countNode = document.getElementById('heroCatalogCount');
    const categoryNode = document.getElementById('heroCategoryCount');
    const brandNode = document.getElementById('heroBrandCount');
    const brands = new Set(
        products
            .map(product => String(product.brand || '').trim())
            .filter(Boolean)
    );

    if (resultNode) {
        resultNode.textContent = `Найдено товаров: ${products.length}`;
    }
    if (countNode) {
        countNode.textContent = products.length;
    }
    if (categoryNode) {
        categoryNode.textContent = categoriesById.size;
    }
    if (brandNode) {
        brandNode.textContent = brands.size;
    }
}

function renderEmptyCatalog(message) {
    const productList = document.getElementById('productList');
    productList.innerHTML = `
        <div class="empty-state catalog-empty">
            <h3>Ничего не найдено</h3>
            <p>${escapeHtml(message || 'Попробуйте изменить запрос или ослабить фильтры.')}</p>
        </div>
    `;
}

function loadCategories() {
    return fetch('./DAO/category_DAO.php?action=getAllCategoriesJson')
        .then(response => response.json())
        .then(data => {
            const select = document.getElementById('categorySelect');
            if (!select) {
                return data;
            }

            categoriesById.clear();
            select.innerHTML = '<option value="">Все категории</option>';
            data.forEach(category => {
                categoriesById.set(Number(category.id), category.name);
                const option = document.createElement('option');
                option.value = category.id;
                option.textContent = category.name;
                select.appendChild(option);
            });

            const categoryNode = document.getElementById('heroCategoryCount');
            if (categoryNode) {
                categoryNode.textContent = data.length;
            }

            return data;
        });
}

function loadUserCart() {
    if (typeof globalUserId !== 'undefined' && String(globalUserId) !== '0') {
        return fetch(`/DAO/user_cart_DAO.php?action=getUserCartByUserIdJson&userId=${globalUserId}`)
            .then(response => response.json())
            .then(data => {
                const cartItems = new Set();
                data.forEach(item => cartItems.add(item.product_id));
                updateCartIndicator(cartItems.size);
                return cartItems;
            })
            .catch(error => {
                console.error('Ошибка при загрузке корзины:', error);
                updateCartIndicator(0);
                return new Set();
            });
    }
    updateCartIndicator(0);
    return Promise.resolve(new Set());
}

function updateCartIndicator(count) {
    const cartIndicator = document.getElementById('cartIndicator');
    if (!cartIndicator) {
        return;
    }
    if (count > 0) {
        cartIndicator.textContent = count;
        cartIndicator.style.display = 'inline-flex';
    } else {
        cartIndicator.style.display = 'none';
    }
}

function renderProducts(data, cartItems) {
    const productList = document.getElementById('productList');
    productList.innerHTML = '';
    setCatalogSummary(data);

    if (!data.length) {
        renderEmptyCatalog('По текущим параметрам товары не найдены. Попробуйте сбросить часть фильтров.');
        return;
    }

    data.forEach(product => {
        const isProductInCart = cartItems.has(product.id);
        const productDiv = document.createElement('article');
        productDiv.className = 'product';
        productDiv.addEventListener('click', () => openProductModal(product.id));

        const metaItems = [
            product.brand,
            product.manufacturer,
            product.energy_consumption ? `${product.energy_consumption}` : '',
        ].filter(Boolean).slice(0, 3);

        productDiv.innerHTML = `
            <div class="product__media">
                <div class="product__badge-row">
                    <span class="product__category">${escapeHtml(getCategoryName(product.category_id))}</span>
                    <span class="${stockClass(product.quantity)}">${escapeHtml(stockLabel(product.quantity))}</span>
                </div>
                <img src="${escapeHtml(product.image_url || '/images/other/r-favicon-32x32.png')}" alt="${escapeHtml(product.name)}">
            </div>
            <div class="product__copy">
                <h3 class="product__title">${escapeHtml(product.name)}</h3>
                <p class="product__description">${escapeHtml(truncateText(product.description))}</p>
                <div class="product__meta">
                    ${metaItems.map(item => `<span>${escapeHtml(item)}</span>`).join('')}
                </div>
                <div class="product-price-cart">
                    <div class="product__price">
                        <small>Стоимость</small>
                        <strong>${formatCurrency(product.price)}</strong>
                    </div>
                    <button class="icon-container" type="button" aria-label="${isProductInCart ? 'Открыть корзину' : 'Добавить в корзину'}">
                        <i class="fa-solid ${isProductInCart ? 'fa-check' : 'fa-plus'}" aria-hidden="true"></i>
                    </button>
                </div>
            </div>
        `;

        productDiv.querySelector('.icon-container')?.addEventListener('click', function (event) {
            event.stopPropagation();
            if (isProductInCart) {
                openCart();
            } else {
                addToCart(product.id);
            }
        });

        productList.appendChild(productDiv);
    });
}

function loadProducts(filters = {}) {
    const url = buildUrlWithFilters('./DAO/product_DAO.php?action=getAllProductsJson', filters);
    loadUserCart().then(cartItems => {
        fetch(url)
            .then(response => response.json())
            .then(data => renderProducts(data, cartItems))
            .catch(error => {
                console.error('Ошибка при загрузке товаров:', error);
                renderEmptyCatalog('Не удалось загрузить каталог. Обновите страницу немного позже.');
            });
    });
}

function openProductModal(productId) {
    loadUserCart().then(cartItems => {
        fetch(`./DAO/product_DAO.php?action=getProductById&id=${productId}`)
            .then(response => response.json())
            .then(product => {
                const modalContent = document.getElementById('modalProductContent');
                const modal = document.getElementById('productModal');
                const isProductInCart = cartItems.has(product.id);
                const buttonText = isProductInCart ? 'Открыть корзину' : 'Добавить в корзину';
                const buttonClass = isProductInCart ? 'btn btn-secondary' : 'btn btn-primary';
                const specs = [
                    ['Категория', getCategoryName(product.category_id)],
                    ['Остаток', `${product.quantity} шт.`],
                    ['Производитель', product.manufacturer || 'Не указан'],
                    ['Бренд', product.brand || 'Не указан'],
                    ['Энергопотребление', product.energy_consumption || 'Не указано'],
                    ['Цвет', product.color || 'Не указан'],
                    ['Гарантия', `${product.warranty || 0} мес.`],
                ];

                modalContent.innerHTML = `
                    <div class="modal-product-details">
                        <div class="modal-product-media">
                            <img src="${escapeHtml(product.image_url || '/images/other/r-favicon-32x32.png')}" alt="${escapeHtml(product.name)}">
                        </div>
                        <div class="modal-product-info">
                            <span class="badge"><i class="fas fa-box-open" aria-hidden="true"></i> ${escapeHtml(getCategoryName(product.category_id))}</span>
                            <h3>${escapeHtml(product.name)}</h3>
                            <p class="modal-product-lead">${escapeHtml(product.description || 'Подробное описание отсутствует.')}</p>
                            <div class="modal-product-price">
                                <strong>${formatCurrency(product.price)}</strong>
                                <span>${escapeHtml(stockLabel(product.quantity))}</span>
                            </div>
                            <div class="modal-product-specs">
                                ${specs.map(([label, value]) => `
                                    <article>
                                        <span>${escapeHtml(label)}</span>
                                        <strong>${escapeHtml(value)}</strong>
                                    </article>
                                `).join('')}
                            </div>
                            <div class="modal-product-actions">
                                <button id="modalCartButton" class="${buttonClass}" type="button">
                                    <i class="fa-solid ${isProductInCart ? 'fa-check' : 'fa-plus'}" aria-hidden="true"></i>
                                    ${buttonText}
                                </button>
                                <button class="btn btn-ghost" type="button" onclick="closeModal()">Закрыть карточку</button>
                            </div>
                        </div>
                    </div>
                `;

                modalContent.querySelector('#modalCartButton')?.addEventListener('click', function () {
                    if (isProductInCart) {
                        openCart();
                    } else {
                        addToCart(product.id);
                    }
                });

                modal.style.display = 'flex';
                document.body.style.overflow = 'hidden';
            })
            .catch(error => console.error('Ошибка при загрузке товара:', error));
    });
}

function closeModal() {
    document.getElementById('productModal').style.display = 'none';
    document.body.style.overflow = '';
}

document.addEventListener('DOMContentLoaded', function () {
    const sidebarHandle = document.getElementById('sidebarHandle');
    const sidebar = document.getElementById('advancedFilterSidebar');
    const checkbox = document.getElementById('advancedFilterCheckbox');
    const productModal = document.getElementById('productModal');

    sidebarHandle?.addEventListener('click', function () {
        if (!checkbox) {
            return;
        }
        checkbox.checked = !checkbox.checked;
        toggleAdvancedFilter();
    });

    productModal?.addEventListener('click', function (event) {
        if (event.target === productModal) {
            closeModal();
        }
    });

    sidebar?.addEventListener('click', function (event) {
        if (event.target === sidebar) {
            closeAdvancedFilters();
        }
    });

    document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape') {
            closeModal();
            if (checkbox?.checked) {
                closeAdvancedFilters();
            }
        }
    });
});

function filterByCategory() {
    applyAdvancedFilters();
}

function searchProducts(filters = {}) {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(() => {
        const searchText = document.getElementById('searchInput').value.toLowerCase();
        const categoryId = document.getElementById('categorySelect').value;
        filters.searchText = searchText;
        filters.categoryId = categoryId;
        if (document.getElementById('advancedFilterCheckbox').checked) {
            const optionMap = {
                priceMin: 'priceMin',
                priceMax: 'priceMax',
                color: 'colorSelect',
                manufacturer: 'manufacturerSelect',
                brand: 'brandSelect',
                energyConsumption: 'energyConsumptionSelect',
                warranty: 'warrantySelect'
            };
            Object.keys(optionMap).forEach(key => {
                const value = document.getElementById(optionMap[key])?.value;
                if (value) {
                    filters[key] = value;
                }
            });
        }
        loadProducts(filters);
    }, 280);
}

function openProfile() {
    window.location.href = isLoggedIn ? '/profile' : '/login';
}

function openCart() {
    window.location.href = isLoggedIn ? '/cart' : '/login';
}

function addToCart(productId) {
    if (!isLoggedIn) {
        window.location.href = '/login';
        return;
    }

    fetch('/DAO/user_cart_DAO.php', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/x-www-form-urlencoded',
        },
        body: `action=addUserCart&user_id=${globalUserId}&product_id=${productId}&quantity=1`
    })
        .then(response => response.json())
        .then(data => {
            if (data.success) {
                alert('Товар добавлен в корзину.');
                window.location.reload();
            } else {
                console.error('Ошибка при добавлении в корзину:', data.message);
            }
        })
        .catch(error => console.error('Ошибка при добавлении в корзину:', error));
}

function initializeSlider() {
    const sliderContainer = document.getElementById('slider');
    if (!sliderContainer || sliderContainer.dataset.initialized === 'true') {
        return;
    }
    sliderContainer.dataset.initialized = 'true';

    const images = ['/images/other/promo_1.png', '/images/other/promo_2.png'];
    sliderContainer.querySelector('.slider-inner')?.remove();
    const sliderInner = document.createElement('div');
    sliderInner.classList.add('slider-inner');

    const slides = images.map((image, index) => {
        const slide = document.createElement('div');
        slide.classList.add('slider-image');
        if (index === 0) {
            slide.classList.add('is-active');
        }

        const img = document.createElement('img');
        img.src = image;
        img.alt = `Промо-баннер ${index + 1}`;
        slide.appendChild(img);
        sliderInner.appendChild(slide);
        return slide;
    });

    sliderContainer.prepend(sliderInner);

    let currentImageIndex = 0;
    let intervalId;

    function showSlide(nextIndex) {
        slides[currentImageIndex]?.classList.remove('is-active');
        currentImageIndex = (nextIndex + slides.length) % slides.length;
        slides[currentImageIndex]?.classList.add('is-active');
    }

    function moveToNextImage() {
        showSlide(currentImageIndex + 1);
    }

    function startSlider() {
        clearInterval(intervalId);
        intervalId = setInterval(moveToNextImage, 8000);
    }

    document.getElementById('prevButton')?.addEventListener('click', () => {
        showSlide(currentImageIndex - 1);
        startSlider();
    });

    document.getElementById('nextButton')?.addEventListener('click', () => {
        moveToNextImage();
        startSlider();
    });

    startSlider();
}

function closeAdvancedFilters() {
    const checkbox = document.getElementById('advancedFilterCheckbox');
    const sidebar = document.getElementById('advancedFilterSidebar');
    const sidebarHandle = document.getElementById('sidebarHandle');

    if (checkbox) {
        checkbox.checked = false;
    }
    sidebar?.classList.remove('active');
    sidebarHandle?.classList.remove('active');
    applyAdvancedFilters();
}

function toggleAdvancedFilter() {
    const sidebar = document.getElementById('advancedFilterSidebar');
    const sidebarHandle = document.getElementById('sidebarHandle');
    const isChecked = document.getElementById('advancedFilterCheckbox').checked;
    if (isChecked) {
        sidebar.classList.add('active');
        sidebarHandle.classList.add('active');
        loadAdvancedFilters();
        applyAdvancedFilters();
    } else {
        sidebar.classList.remove('active');
        sidebarHandle.classList.remove('active');
        applyAdvancedFilters();
    }
}

function loadAdvancedFilters() {
    fetch('./DAO/product_DAO.php?action=getPriceRange')
        .then(response => response.json())
        .then(priceRange => {
            const minPrice = Number(priceRange.minPrice) || 0;
            const maxPrice = Number(priceRange.maxPrice) || 100000;
            const sidebar = document.getElementById('advancedFilterSidebar');
            sidebar.innerHTML = `
                <div class="sidebar__head">
                    <div>
                        <span class="page-kicker">Фильтры</span>
                        <h3>Точная настройка каталога</h3>
                        <p>Уточните диапазон цены и дополнительные характеристики товаров.</p>
                    </div>
                    <button class="close-sidebar" type="button" aria-label="Закрыть фильтры" onclick="closeAdvancedFilters()">&times;</button>
                </div>
                <div class="sidebar__group">
                    <label for="priceRange">Цена</label>
                    <div id="priceRange"></div>
                    <div class="price-inputs">
                        <input type="number" id="priceMin" value="${minPrice}" min="${minPrice}" max="${maxPrice}">
                        <input type="number" id="priceMax" value="${maxPrice}" min="${minPrice}" max="${maxPrice}">
                    </div>
                </div>
                <div class="sidebar__group">
                    <label for="colorSelect">Цвет</label>
                    <select id="colorSelect" onchange="applyAdvancedFilters()"><option value="">Все варианты</option></select>
                </div>
                <div class="sidebar__group">
                    <label for="manufacturerSelect">Производитель</label>
                    <select id="manufacturerSelect" onchange="applyAdvancedFilters()"><option value="">Все варианты</option></select>
                </div>
                <div class="sidebar__group">
                    <label for="brandSelect">Бренд</label>
                    <select id="brandSelect" onchange="applyAdvancedFilters()"><option value="">Все варианты</option></select>
                </div>
                <div class="sidebar__group">
                    <label for="energyConsumptionSelect">Энергопотребление</label>
                    <select id="energyConsumptionSelect" onchange="applyAdvancedFilters()"><option value="">Все варианты</option></select>
                </div>
                <div class="sidebar__group">
                    <label for="warrantySelect">Гарантия</label>
                    <select id="warrantySelect" onchange="applyAdvancedFilters()"><option value="">Все варианты</option></select>
                </div>
            `;

            $('#priceRange').slider({
                range: true,
                min: minPrice,
                max: maxPrice,
                values: [minPrice, maxPrice],
                slide: function (event, ui) {
                    $('#priceMin').val(ui.values[0]);
                    $('#priceMax').val(ui.values[1]);
                    applyAdvancedFilters();
                }
            });

            $('#priceMin, #priceMax').on('change', function () {
                $('#priceRange').slider('values', [$('#priceMin').val(), $('#priceMax').val()]);
                applyAdvancedFilters();
            });

            fetchFilters();
        });
}

function applyAdvancedFilters() {
    const filters = {
        searchText: document.getElementById('searchInput').value.toLowerCase(),
        categoryId: document.getElementById('categorySelect').value,
    };
    if (document.getElementById('advancedFilterCheckbox').checked) {
        const map = {
            priceMin: 'priceMin',
            priceMax: 'priceMax',
            color: 'colorSelect',
            manufacturer: 'manufacturerSelect',
            brand: 'brandSelect',
            energyConsumption: 'energyConsumptionSelect',
            warranty: 'warrantySelect'
        };
        Object.keys(map).forEach(key => {
            const value = document.getElementById(map[key])?.value;
            if (value) {
                filters[key] = value;
            }
        });
    }
    loadProducts(filters);
}

function fetchFilters() {
    fetch('./DAO/product_DAO.php?action=getFilterOptions')
        .then(response => response.json())
        .then(data => {
            populateSelect('colorSelect', data.colors);
            populateSelect('manufacturerSelect', data.manufacturers);
            populateSelect('brandSelect', data.brands);
            populateSelect('energyConsumptionSelect', data.energyConsumptions);
            populateSelect('warrantySelect', data.warranties);
        });
}

function populateSelect(selectId, options) {
    const select = document.getElementById(selectId);
    if (!select) {
        return;
    }
    select.innerHTML = '<option value="">Все варианты</option>';
    options.forEach(option => {
        const opt = document.createElement('option');
        opt.value = option;
        opt.textContent = option;
        select.appendChild(opt);
    });
}

function buildUrlWithFilters(baseUrl, filters) {
    const url = new URL(baseUrl, window.location.origin);
    Object.keys(filters).forEach(key => {
        if (filters[key] !== undefined && filters[key] !== null && filters[key] !== '') {
            url.searchParams.append(key, filters[key]);
        }
    });
    return url;
}
