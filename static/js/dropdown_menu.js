// shared behaviour for all <details> dropdown menus 
const MENU_SELECTOR = 'details.heading-menu[open], details.user-menu[open]';

// close any open menu when clicking outside it
document.addEventListener('click', (e) => {
    document.querySelectorAll(MENU_SELECTOR).forEach((menu) => {
        if (!menu.contains(e.target)) menu.removeAttribute('open');
    });
});

// a button inside a menu (e.g. "+ New ingredient") closes the menu too
document.querySelectorAll('details.heading-menu button').forEach((btn) => {
    btn.addEventListener('click', () => btn.closest('details').removeAttribute('open'));
});

// Escape closes any open menu and returns focus to its toggle
document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    document.querySelectorAll(MENU_SELECTOR).forEach((menu) => {
        menu.removeAttribute('open');
        menu.querySelector('summary').focus();
    });
});
