import {
    Chart,
    registerables
} from '../vendor/chart.js';

Chart.register(...registerables);

// Values come from the administrator-only JSON view; tables also expose the chart data.
const analyticsForm = document.getElementById('analytics-filter');
const analyticsStatus = document.getElementById('analytics-status');
let charts = [];

function updateChartTheme() {
    const style = getComputedStyle(document.documentElement);
    Chart.defaults.color = style.getPropertyValue('--bs-body-color');
    Chart.defaults.borderColor = style.getPropertyValue('--bs-border-color');
    for (const chart of charts) {
        for (const scale of Object.values(chart.options.scales)) {
            scale.ticks.color = Chart.defaults.color;
            scale.grid.color = Chart.defaults.borderColor;
            scale.border.color = Chart.defaults.borderColor;
        }
        chart.update('none');
    }
}

updateChartTheme();
document.addEventListener('change', event => {
    if (event.target.id === 'theme-toggle') updateChartTheme();
});

function renderTable(id, rows, columns) {
    const body = document.getElementById(id);
    body.replaceChildren();
    for (const row of rows) {
        const tr = document.createElement('tr');
        for (const column of columns) {
            const td = document.createElement('td');
            td.textContent = column(row);
            tr.append(td);
        }
        body.append(tr);
    }
    if (!rows.length) {
        const td = document.createElement('td');
        td.colSpan = columns.length;
        td.textContent = 'No data for this selection.';
        const tr = document.createElement('tr');
        tr.append(td);
        body.append(tr);
    }
}

function drawChart(id, type, labels, datasets, scales = {}) {
    charts.push(new Chart(document.getElementById(id), {
        type,
        data: {
            labels,
            datasets
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: false,
            scales
        }
    }));
}

async function loadAnalytics(event) {
    if (event) event.preventDefault();
    const button = analyticsForm.querySelector('button[type="submit"]');
    if (button) button.disabled = true;
    analyticsStatus.textContent = 'Loading Analytics…';
    try {
        const query = new URLSearchParams(new FormData(analyticsForm));
        const response = await fetch(`${analyticsForm.dataset.url}?${query}`, {
            headers: {
                'Accept': 'application/json'
            },
            credentials: 'same-origin'
        });
        if (response.redirected) {
            window.location.assign(document.body.dataset.loginUrl);
            return;
        }
        const data = await response.json().catch(() => null);
        if (!response.ok || !data) throw new Error(
            'Unable to load analytics. Check your date range and administrator access.');
        document.getElementById('total-orders').textContent = data.summary.orders;
        document.getElementById('total-revenue').textContent = Number(data.summary.revenue)
            .toFixed(2);
        let daily = data.daily;
        // Include days without orders so the revenue chart does not skip quiet days.
        const start = analyticsForm.elements.start.value;
        const end = analyticsForm.elements.end.value;
        if (start && end) {
            const byDay = new Map(daily.map(row => [row.day.slice(0, 10), row]));
            daily = [];
            for (let day = new Date(`${start}T00:00:00Z`); day <= new Date(
                `${end}T00:00:00Z`); day.setUTCDate(day.getUTCDate() + 1)) {
                const key = day.toISOString().slice(0, 10);
                daily.push(byDay.get(key) || {
                    day: key,
                    revenue: 0,
                    orders: 0
                });
            }
        }
        renderTable('daily-table', daily, [r => r.day, r => r.orders, r => Number(r.revenue)
            .toFixed(2)
        ]);
        renderTable('sellers-table', data.best_sellers, [r => r.title, r => r.quantity]);
        renderTable('ratings-table', data.highest_rated, [r => r.title, r => Number(r.average)
            .toFixed(2), r => r.count
        ]);
        renderTable('categories-table', data.category_views, [r => r.category, r => r.views]);
        renderTable('searches-table', data.searches, [r => r.term, r => r.count]);
        charts.forEach(chart => chart.destroy());
        charts = [];
        drawChart('daily-chart', 'line', daily.map(r => r.day), [{
            label: 'Revenue',
            data: daily.map(r => Number(r.revenue)),
            borderColor: '#3b82f6',
            yAxisID: 'y'
        }, {
            label: 'Orders',
            data: daily.map(r => r.orders),
            borderColor: '#2b936b',
            yAxisID: 'orders'
        }], {
            y: {
                beginAtZero: true
            },
            orders: {
                beginAtZero: true,
                position: 'right',
                grid: {
                    drawOnChartArea: false
                },
                ticks: {
                    precision: 0
                }
            }
        });
        drawChart('sellers-chart', 'bar', data.best_sellers.map(r => r.title), [{
            label: 'Units Sold',
            data: data.best_sellers.map(r => r.quantity),
            backgroundColor: '#3b82f6'
        }], {
            y: {
                beginAtZero: true,
                ticks: {
                    precision: 0
                }
            }
        });
        drawChart('ratings-chart', 'bar', data.highest_rated.map(r => r.title), [{
            label: 'Average Rating',
            data: data.highest_rated.map(r => Number(r.average)),
            backgroundColor: '#2b936b'
        }], {
            y: {
                beginAtZero: true,
                max: 5
            }
        });
        drawChart('categories-chart', 'bar', data.category_views.map(r => r.category), [{
            label: 'Views',
            data: data.category_views.map(r => r.views),
            backgroundColor: '#946bd6'
        }], {
            y: {
                beginAtZero: true,
                ticks: {
                    precision: 0
                }
            }
        });
        analyticsStatus.textContent = 'Analytics updated for the selected dates and category.';
    } catch (error) {
        analyticsStatus.textContent = error.message ||
            'Unable to load analytics. Please try again.';
    } finally {
        if (button) button.disabled = false;
    }
}

if (analyticsForm) {
    analyticsForm.addEventListener('submit', loadAnalytics);
    loadAnalytics();
}
