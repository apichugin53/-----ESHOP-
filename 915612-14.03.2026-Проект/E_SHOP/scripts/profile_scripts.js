let globalUserId;

function escapeHtml(value) {
    return String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function formatDate(value) {
    if (!value) {
        return 'Не указана';
    }
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) {
        return value;
    }
    return date.toLocaleDateString('ru-RU');
}

function formatCurrency(value) {
    return Number(value || 0).toLocaleString('ru-RU', { minimumFractionDigits: 0, maximumFractionDigits: 2 });
}

function orderStatusMarkup(status) {
    const text = String(status || '').trim();
    const normalized = text.toLowerCase();
    let className = 'status-pill';
    if (normalized.includes('выполн')) {
        className += ' status-pill--done';
    } else if (normalized.includes('отмен')) {
        className += ' status-pill--cancelled';
    } else {
        className += ' status-pill--pending';
    }
    return `<span class="${className}">${escapeHtml(text || 'Неизвестно')}</span>`;
}

function openModalById(modalId) {
    const modal = document.getElementById(modalId);
    if (!modal) {
        return;
    }
    modal.style.display = 'flex';
    document.body.style.overflow = 'hidden';
}

function closeModalById(modalId) {
    const modal = document.getElementById(modalId);
    if (!modal) {
        return;
    }
    modal.style.display = 'none';
    document.body.style.overflow = '';
}

document.addEventListener('DOMContentLoaded', function () {
    if (!username) {
        window.location.href = '/login';
        return;
    }

    loadProfile(username);

    document.querySelector('.edit-profile-btn')?.addEventListener('click', function () {
        document.getElementById('editUsername').value = document.getElementById('username').textContent;
        document.getElementById('editEmail').value = document.getElementById('email').textContent;
        document.getElementById('editPhone').value = document.getElementById('phone').textContent;
        openModalById('editProfileModal');
    });

    document.getElementById('avatar_file')?.addEventListener('change', function () {
        const fileLabel = document.getElementById('file-chosen');
        fileLabel.textContent = this.files.length > 0 ? this.files[0].name : 'Файл не выбран';
    });

    document.getElementById('addressForm')?.addEventListener('submit', function (event) {
        event.preventDefault();
        const formData = new FormData(this);
        const addressId = formData.get('addressId');
        formData.append('action', addressId ? 'updateExistingUserAddress' : 'addNewUserAddress');
        if (addressId) {
            formData.append('id', addressId);
        }
        formData.append('user_id', globalUserId);
        fetch('/DAO/user_address_DAO.php', { method: 'POST', body: formData })
            .then(response => response.json())
            .then(data => {
                alert(data.message);
                if (data.success) {
                    closeAddressModal();
                    loadAddresses();
                }
            });
    });

    document.getElementById('editProfileForm')?.addEventListener('submit', function (event) {
        event.preventDefault();
        const formData = new FormData(this);
        formData.append('action', 'updateProfile');
        formData.append('id', globalUserId);
        fetch('/DAO/user_DAO.php', {
            method: 'POST',
            body: formData
        })
            .then(response => response.json())
            .then(data => {
                alert(data.message);
                if (data.success) {
                    closeUserModal();
                    loadProfile(document.getElementById('editUsername').value);
                }
            });
    });

    ['editProfileModal', 'addressModal', 'orderDetailsModal'].forEach(modalId => {
        document.getElementById(modalId)?.addEventListener('click', function (event) {
            if (event.target.id === modalId) {
                closeModalById(modalId);
            }
        });
    });

    document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape') {
            closeUserModal();
            closeAddressModal();
            closeOrderModal();
        }
    });
});

function loadProfile(currentUsername) {
    fetch(`/DAO/user_DAO.php?action=getUserByUsername&username=${encodeURIComponent(currentUsername)}`)
        .then(response => response.json())
        .then(data => {
            if (!data || data.error) {
                throw new Error(data?.error || 'Пользователь не найден.');
            }
            displayProfile(data);
            return fetch(`/DAO/user_DAO.php?action=getUserIdByUsername&username=${encodeURIComponent(currentUsername)}`);
        })
        .then(response => response.json())
        .then(userIdData => {
            globalUserId = userIdData.id;
            loadAddresses();
            loadOrders();
        })
        .catch(() => {
            window.location.href = '/login';
        });
}

function displayProfile(userData) {
    document.getElementById('username').textContent = userData.username;
    document.getElementById('email').textContent = userData.email || 'Не указан';
    document.getElementById('phone').textContent = userData.phone || 'Не указан';
    document.querySelector('.profile-photo img').src = userData.avatar_url || '/images/users/default.png';
}

function loadAddresses() {
    fetch(`/DAO/user_address_DAO.php?action=getUserAddressesByUserIdJson&userId=${globalUserId}`)
        .then(response => response.json())
        .then(data => {
            const tableBody = document.getElementById('addressTable').querySelector('tbody');
            tableBody.innerHTML = '';
            document.getElementById('profileAddressCount').textContent = data.length;

            if (!data.length) {
                tableBody.innerHTML = '<tr><td colspan="3" class="profile-empty">Адресов пока нет.</td></tr>';
                return;
            }

            data.forEach(address => {
                const row = tableBody.insertRow();
                row.insertCell(0).textContent = address.id;
                row.insertCell(1).textContent = address.address;
                const actionsCell = row.insertCell(2);
                const actionWrap = document.createElement('span');
                actionWrap.className = 'address-actions';

                const editButton = document.createElement('i');
                editButton.className = 'fas fa-edit';
                editButton.title = 'Редактировать';
                editButton.addEventListener('click', function () {
                    openEditAddressModal(address);
                });

                const deleteButton = document.createElement('i');
                deleteButton.className = 'fas fa-trash-alt';
                deleteButton.title = 'Удалить';
                deleteButton.addEventListener('click', function () {
                    deleteAddress(address.id);
                });

                actionWrap.append(editButton, deleteButton);
                actionsCell.appendChild(actionWrap);
            });
        });
}

function deleteAddress(addressId) {
    if (!confirm(`Удалить адрес #${addressId}?`)) {
        return;
    }
    fetch('/DAO/user_address_DAO.php', {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: `action=deleteUserAddress&id=${addressId}`
    })
        .then(response => response.json())
        .then(data => {
            alert(data.message);
            if (data.success) {
                loadAddresses();
            }
        });
}

function openAddAddressModal() {
    document.getElementById('addressId').value = '';
    document.getElementById('addressInput').value = '';
    document.getElementById('modalAddressTitle').textContent = 'Новый адрес';
    openModalById('addressModal');
}

function openEditAddressModal(address) {
    document.getElementById('addressId').value = address.id;
    document.getElementById('addressInput').value = address.address;
    document.getElementById('modalAddressTitle').textContent = 'Редактирование адреса';
    openModalById('addressModal');
}

function closeAddressModal() {
    closeModalById('addressModal');
}

function closeUserModal() {
    closeModalById('editProfileModal');
}

function loadOrders() {
    fetch(`/DAO/order_DAO.php?action=getAllOrdersByUserIdJson&userId=${globalUserId}`)
        .then(response => response.json())
        .then(data => {
            const tableBody = document.getElementById('orderTable').querySelector('tbody');
            tableBody.innerHTML = '';
            document.getElementById('profileOrderCount').textContent = data.length;
            document.getElementById('profileLastOrder').textContent = data.length ? formatDate(data[0].order_date) : 'Пока нет';

            if (!data.length) {
                tableBody.innerHTML = '<tr><td colspan="3" class="profile-empty">Заказов пока нет.</td></tr>';
                return;
            }

            data.forEach(order => {
                const row = tableBody.insertRow();
                row.insertCell(0).textContent = order.id;
                row.insertCell(1).textContent = formatDate(order.order_date);
                row.insertCell(2).innerHTML = orderStatusMarkup(order.status);
                row.style.cursor = 'pointer';
                row.addEventListener('click', () => displayOrderDetails(order));
            });
        });
}

function displayOrderDetails(order) {
    document.getElementById('detailOrderId').textContent = order.id;
    document.getElementById('detailOrderDate').textContent = formatDate(order.order_date);
    document.getElementById('detailOrderStatus').innerHTML = orderStatusMarkup(order.status);
    document.getElementById('detailOrderTotalPrice').textContent = formatCurrency(order.total_price);
    document.getElementById('detailOrderAddress').textContent = order.delivery_address;

    fetch(`/DAO/order_details_DAO.php?action=getAllOrderDetailsByOrderIdJson&orderId=${order.id}`)
        .then(response => response.json())
        .then(items => {
            const itemsList = document.getElementById('orderItemsList');
            itemsList.innerHTML = '';

            if (!items.length) {
                itemsList.innerHTML = '<li class="profile-empty">Товары в заказе отсутствуют.</li>';
                openModalById('orderDetailsModal');
                return;
            }

            items.forEach(item => fetchProductDetails(item.product_id, item.quantity, item.price_per_item));
            openModalById('orderDetailsModal');
        });
}

function fetchProductDetails(productId, quantity, pricePerItem) {
    fetch(`/DAO/product_DAO.php?action=getProductById&id=${productId}`)
        .then(response => response.json())
        .then(product => {
            const itemsList = document.getElementById('orderItemsList');
            const li = document.createElement('li');
            li.innerHTML = `
                <img src="${escapeHtml(product.image_url || '/images/other/r-favicon-32x32.png')}" alt="${escapeHtml(product.name)}">
                <div>
                    <strong>${escapeHtml(product.name)}</strong><br>
                    <span>Количество: ${quantity} · Цена за единицу: ${formatCurrency(pricePerItem)} ₽</span>
                </div>
            `;
            itemsList.appendChild(li);
        });
}

function closeOrderModal() {
    closeModalById('orderDetailsModal');
}
