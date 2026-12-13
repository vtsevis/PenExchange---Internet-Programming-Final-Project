const localTimeFormat = new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
    hourCycle: 'h23'
});
for (const element of document.querySelectorAll('time[data-local-time]')) {
    element.textContent = localTimeFormat.format(new Date(element.dateTime));
    element.title = localTimeFormat.resolvedOptions().timeZone;
}

for (const form of document.querySelectorAll('[data-favorite-form]')) {
    form.addEventListener('submit', async event => {
        event.preventDefault();
        const button = form.querySelector('button');
        button.disabled = true;
        try {
            const response = await fetch(form.action, {
                method: 'POST',
                body: new FormData(form),
                headers: {
                    Accept: 'application/json'
                }
            });
            if (response.redirected) {
                window.location.assign(form.dataset.loginUrl);
                return;
            }
            if (!response.ok) throw new Error(
                'Could not update your favourite. Please try again.');
            const data = await response.json();
            button.setAttribute('aria-pressed', String(data.saved));
            button.title = data.saved ? 'Remove Favourite' : 'Save Favourite';
            button.querySelector('span').textContent = data.saved ? '♥' : '♡';
        } catch (error) {
            alert(error.message);
        } finally {
            button.disabled = false;
        }
    });
}

const inspections = document.querySelectorAll('[data-inspection]');
if (inspections.length) {
    const total = document.getElementById('checkout-total');
    function updateCheckoutTotal() {
        let fee = 0;
        for (const inspection of inspections) {
            if (inspection.checked) {
                fee += Number(inspection.dataset.inspection) * Number(inspection.dataset.quantity);
            }
        }
        document.getElementById('inspection-total').textContent = fee.toFixed(2);
        total.textContent = (Number(total.dataset.subtotal) + fee).toFixed(2);
    }
    for (const inspection of inspections) {
        inspection.addEventListener('change', updateCheckoutTotal);
    }
    updateCheckoutTotal();
}

const sameAsShipping = document.getElementById('same-as-shipping');
if (sameAsShipping) {
    const billingFields = document.getElementById('billing-fields');
    function updateBillingFields() {
        billingFields.hidden = sameAsShipping.checked;
        billingFields.disabled = sameAsShipping.checked;
        document.getElementById('shipping-summary').hidden = !sameAsShipping.checked;
    }
    sameAsShipping.addEventListener('change', updateBillingFields);
    updateBillingFields();
}

const reviewForm = document.querySelector('[data-review-form]');
if (reviewForm) {
    reviewForm.addEventListener('submit', async event => {
        event.preventDefault();
        const status = document.getElementById('review-status');
        const button = reviewForm.querySelector('button');
        button.disabled = true;
        status.textContent = 'Saving…';
        try {
            const response = await fetch(reviewForm.dataset.url, {
                method: 'POST',
                body: new FormData(reviewForm),
                headers: {
                    'Accept': 'application/json'
                }
            });
            if (response.redirected) {
                window.location.assign(document.body.dataset.loginUrl);
                return;
            }
            const data = await response.json().catch(() => null);
            if (!response.ok || !data) throw new Error(data?.error ||
                'Could not save your review. Please try again.');
            document.getElementById('rating-average').textContent = Number(data
                .average || 0).toFixed(1);
            document.getElementById('rating-count').textContent = data.count;
            document.getElementById('my-rating').textContent = data.rating;
            document.getElementById('my-comment').textContent = data.comment;
            document.getElementById('my-review').classList.remove('d-none');
            status.textContent = 'Review saved.';
        } catch (error) {
            status.textContent = error.message || 'Could not save your review.';
        } finally {
            button.disabled = false;
        }
    });
}
