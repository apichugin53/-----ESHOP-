function formatCurrency(value) {
    return `${Number(value || 0).toLocaleString('ru-RU', { minimumFractionDigits: 0, maximumFractionDigits: 2 })} ₽`;
}

function escapeHtml(value) {
    return String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function updateTotalAmountDisplay(totalAmount) {
    document.getElementById('totalAmount').textContent = formatCurrency(totalAmount);
}

function calculateAndDisplayTotal() {
    const cartItems = document.querySelectorAll('.cart-item');
    let totalAmount = 0;
    cartItems.forEach(item => {
        const quantity = Number(item.querySelector('.quantity')?.textContent || 0);
        const price = Number(item.dataset.price || 0);
        totalAmount += quantity * price;
    });
    updateTotalAmountDisplay(totalAmount);
}

function renderEmptyCart() {
    const cartItemsContainer = document.getElementById('cartItems');
    cartItemsContainer.innerHTML = `
        <div class="empty-state cart-empty">
            <h3>Корзина пока пустая</h3>
            <p>Добавьте товары из каталога, и они появятся здесь для оформления заказа.</p>
        </div>
    `;
    updateTotalAmountDisplay(0);
}

function buildCartItemMarkup(item, product) {
    const totalPrice = item.quantity * Number(product.price);
    return `
        <div class="product-info">
            <img src="${escapeHtml(product.image_url || '/images/other/r-favicon-32x32.png')}" alt="${escapeHtml(product.name)}" class="product-image">
            <div class="product-details">
                <h3>${escapeHtml(product.name)}</h3>
                <p>${escapeHtml(product.description || 'Описание доступно в карточке товара.')}</p>
                <p class="cart-item-price" id="price_${item.id}" data-price="${Number(product.price)}">${formatCurrency(product.price)}</p>
            </div>
        </div>
        <div class="quantity-control">
            <i class="fas fa-minus-circle" onclick="decreaseQuantity(${item.id})"></i>
            <span id="quantity_${item.id}" class="quantity">${item.quantity}</span>
            <i class="fas fa-plus-circle" onclick="increaseQuantity(${item.id}, ${product.id})"></i>
        </div>
        <div class="total-price">
            <p id="total_price_${item.id}">${formatCurrency(totalPrice)}</p>
        </div>
        <i class="fas fa-trash-alt remove-item" onclick="removeFromCart(${item.id})"></i>
    `;
}

async function displayCartItems() {
    const response = await fetch(`/DAO/user_cart_DAO.php?action=getUserCartByUserIdJson&userId=${globalUserId}`);
    const data = await response.json();
    const cartItemsContainer = document.getElementById('cartItems');
    cartItemsContainer.innerHTML = '';

    if (!data.length) {
        renderEmptyCart();
        return;
    }

    const entries = await Promise.all(
        data.map(async item => {
            const productResponse = await fetch(`/DAO/product_DAO.php?action=getProductById&id=${item.product_id}`);
            const product = await productResponse.json();
            return { item, product };
        })
    );

    let totalAmount = 0;
    entries.forEach(({ item, product }) => {
        const productDiv = document.createElement('div');
        productDiv.className = 'cart-item';
        productDiv.id = `cart-item-${item.id}`;
        productDiv.dataset.productId = item.product_id;
        productDiv.dataset.price = Number(product.price);
        productDiv.innerHTML = buildCartItemMarkup(item, product);
        cartItemsContainer.appendChild(productDiv);
        totalAmount += item.quantity * Number(product.price);
    });

    updateTotalAmountDisplay(totalAmount);
}

function increaseQuantity(cartId, productId) {
    fetch(`/DAO/product_DAO.php?action=getProductById&id=${productId}`)
        .then(response => response.json())
        .then(product => {
            const currentQuantity = parseInt(document.getElementById(`quantity_${cartId}`).textContent, 10);
            if (currentQuantity < product.quantity) {
                updateCartQuantity(cartId, currentQuantity + 1);
            } else {
                alert('Недостаточно товара на складе.');
            }
        });
}

function decreaseQuantity(cartId) {
    const currentQuantity = parseInt(document.getElementById(`quantity_${cartId}`).textContent, 10);
    if (currentQuantity > 1) {
        updateCartQuantity(cartId, currentQuantity - 1);
    }
}

function updateCartQuantity(cartId, newQuantity) {
    fetch(`/DAO/user_cart_DAO.php?action=updateUserCartQuantity&id=${cartId}&quantity=${newQuantity}`)
        .then(response => response.json())
        .then(data => {
            if (data.success) {
                document.getElementById(`quantity_${cartId}`).textContent = newQuantity;
                updateTotalPrice(cartId, newQuantity);
            } else {
                alert(data.message || 'Не удалось обновить количество.');
            }
        });
}

function updateTotalPrice(cartId, newQuantity) {
    const item = document.getElementById(`cart-item-${cartId}`);
    const price = Number(item?.dataset.price || 0);
    document.getElementById(`total_price_${cartId}`).textContent = formatCurrency(newQuantity * price);
    calculateAndDisplayTotal();
}

function removeFromCart(cartId) {
    if (!confirm('Удалить товар из корзины?')) {
        return;
    }
    fetch(`/DAO/user_cart_DAO.php?action=deleteUserCart&id=${cartId}`, { method: 'POST' })
        .then(response => response.json())
        .then(data => {
            if (data.success) {
                document.getElementById(`cart-item-${cartId}`)?.remove();
                if (!document.querySelector('.cart-item')) {
                    renderEmptyCart();
                    return;
                }
                calculateAndDisplayTotal();
            } else {
                alert(data.message || 'Не удалось удалить товар.');
            }
        });
}

function checkout() {
    const cartItems = document.querySelectorAll('.cart-item');
    if (cartItems.length === 0) {
        alert('Корзина пуста.');
        return;
    }

    fetch(`/DAO/user_address_DAO.php?action=getUserAddressesByUserIdJson&userId=${globalUserId}`)
        .then(response => response.json())
        .then(addresses => {
            const addressSelect = document.getElementById('addressSelect');
            addressSelect.innerHTML = '';
            addresses.forEach(address => {
                const option = document.createElement('option');
                option.value = address.id;
                option.textContent = address.address;
                addressSelect.appendChild(option);
            });
            const deliveryTime = 3 + Math.floor(Math.random() * 5);
            document.getElementById('deliveryTime').textContent = `Ориентировочный срок доставки: ${deliveryTime} дн.`;
            document.getElementById('checkoutModal').style.display = 'flex';
            document.body.style.overflow = 'hidden';
        });
}

function collectCartItems() {
    const cartItems = [];
    document.querySelectorAll('.cart-item').forEach(item => {
        const productId = item.dataset.productId;
        const cartItemId = item.id.substring(10);
        const quantity = parseInt(document.getElementById(`quantity_${cartItemId}`).textContent, 10);
        const price = Number(item.dataset.price || 0);
        cartItems.push({
            product_id: productId,
            quantity: quantity,
            price: price
        });
    });
    return cartItems;
}

function clearCart() {
    fetch(`/DAO/user_cart_DAO.php?action=clearCartByUserId&userId=${globalUserId}`)
        .then(response => response.json())
        .then(data => {
            if (data.success) {
                window.location.reload();
            }
        });
}

function confirmAndSaveAddress(address) {
    if (!address.trim()) {
        alert('Введите адрес.');
        return false;
    }
    if (confirm('Сохранить новый адрес для следующих заказов?')) {
        fetch('/DAO/user_address_DAO.php', {
            method: 'POST',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
            body: `action=addNewUserAddress&user_id=${globalUserId}&address=${encodeURIComponent(address)}`
        }).then(() => {});
    }
    return true;
}

document.addEventListener('DOMContentLoaded', function () {
    const button = document.getElementById('confirmOrderButton');
    const checkoutModal = document.getElementById('checkoutModal');

    checkoutModal?.addEventListener('click', function (event) {
        if (event.target === checkoutModal) {
            closeCheckoutModal();
        }
    });

    document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape') {
            closeCheckoutModal();
        }
    });

    if (!button) {
        return;
    }

    button.addEventListener('click', function () {
        let selectedAddress;
        if (document.getElementById('selectAddress').checked) {
            selectedAddress = document.getElementById('addressSelect').selectedOptions[0]?.textContent || '';
        } else {
            selectedAddress = document.getElementById('addressTextInput').value;
            if (!confirmAndSaveAddress(selectedAddress)) {
                return;
            }
        }

        const totalPrice = document.getElementById('totalAmount').textContent.replace(/\s?₽/g, '').replace(/\s/g, '').replace(',', '.');
        const orderDate = new Date().toISOString().slice(0, 10);
        const cartItems = collectCartItems();

        fetch('/DAO/order_DAO.php', {
            method: 'POST',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
            body: `action=addOrderFromCart&user_id=${globalUserId}&order_date=${orderDate}&total_price=${totalPrice}&delivery_address=${encodeURIComponent(selectedAddress)}`
        })
            .then(response => response.json())
            .then(data => {
                if (!data.success) {
                    alert(data.message || 'Не удалось создать заказ.');
                    return;
                }
                return fetch('/DAO/order_details_DAO.php', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
                    body: `action=addOrderDetailsFromCart&order_id=${data.newId}&cart_items=${encodeURIComponent(JSON.stringify(cartItems))}`
                }).then(response => response.json());
            })
            .then(detailsData => {
                if (detailsData && detailsData.success) {
                    alert('Заказ успешно оформлен.');
                    clearCart();
                }
            });
    });
});

function closeCheckoutModal() {
    document.getElementById('checkoutModal').style.display = 'none';
    document.body.style.overflow = '';
}

function toggleAddressInput(isNewAddress) {
    document.getElementById('addressSelection').style.display = isNewAddress ? 'none' : 'block';
    document.getElementById('addressInput').style.display = isNewAddress ? 'block' : 'none';
}
