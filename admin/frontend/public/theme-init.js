// Применяем тему до первого рендера, чтобы избежать вспышки светлой темы.
(function () {
  try {
    var theme = localStorage.getItem('mp-theme');
    if (theme === 'light') {
      document.documentElement.classList.remove('dark');
    } else {
      document.documentElement.classList.add('dark');
    }
  } catch (e) {
    document.documentElement.classList.add('dark');
  }
})();
