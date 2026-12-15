(() => {
  const toast = document.getElementById('toast');
  let toastTimer;
  function showToast(message) {
    if (!toast) return;
    toast.textContent = message;
    toast.classList.add('visible');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove('visible'), 3200);
  }

  const menuToggle = document.getElementById('menuToggle');
  const header = document.querySelector('.site-header');
  if (menuToggle && header) {
    header.classList.add('menu-ready');
    const closeMenu = () => {
      header.classList.remove('menu-open');
      menuToggle.setAttribute('aria-expanded', 'false');
      menuToggle.setAttribute('aria-label', 'Открыть меню');
    };
    menuToggle.addEventListener('click', () => {
      const opened = header.classList.toggle('menu-open');
      menuToggle.setAttribute('aria-expanded', String(opened));
      menuToggle.setAttribute('aria-label', opened ? 'Закрыть меню' : 'Открыть меню');
    });
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && header.classList.contains('menu-open')) {
        closeMenu();
        menuToggle.focus();
      }
    });
    window.matchMedia('(max-width: 1000px)').addEventListener('change', closeMenu);
  }

  document.querySelectorAll('[data-demo-action]').forEach((button) => {
    button.addEventListener('click', () => showToast('Действие пока демонстрационное. Учёт времени подключим к PostgreSQL на следующем этапе.'));
  });

  const filterButtons = document.querySelectorAll('[data-filter]');
  const search = document.getElementById('catalogSearch');
  const cards = [...document.querySelectorAll('.resource-card')];
  const emptyState = document.getElementById('emptyState');
  let activeFilter = 'Все';

  function filterCatalog() {
    const query = (search?.value || '').trim().toLocaleLowerCase('ru');
    let visible = 0;
    cards.forEach((card) => {
      const kindMatches = activeFilter === 'Все' || card.dataset.kind === activeFilter;
      const textMatches = `${card.dataset.name} ${card.dataset.description}`.includes(query);
      const show = kindMatches && textMatches;
      card.hidden = !show;
      if (show) visible += 1;
    });
    if (emptyState) emptyState.hidden = visible !== 0;
  }

  filterButtons.forEach((button) => {
    button.setAttribute('aria-pressed', String(button.classList.contains('active')));
    button.addEventListener('click', () => {
      activeFilter = button.dataset.filter;
      filterButtons.forEach((item) => {
        item.classList.toggle('active', item === button);
        item.setAttribute('aria-pressed', String(item === button));
      });
      filterCatalog();
    });
  });
  search?.addEventListener('input', filterCatalog);
})();
