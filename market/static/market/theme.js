let theme = 'light';
try {
    theme = localStorage.getItem('penexchange-theme') || theme;
} catch {
    // Browser settings may block saved preferences.
}
document.documentElement.dataset.bsTheme = theme === 'dark' ? 'dark' : 'light';

document.addEventListener('DOMContentLoaded', () => {
    const toggle = document.getElementById('theme-toggle');
    toggle.checked = document.documentElement.dataset.bsTheme === 'dark';
    toggle.addEventListener('change', () => {
        const theme = toggle.checked ? 'dark' : 'light';
        document.documentElement.dataset.bsTheme = theme;
        try {
            localStorage.setItem('penexchange-theme', theme);
        } catch {
            // The switch still works when storage is unavailable.
        }
    });
});
