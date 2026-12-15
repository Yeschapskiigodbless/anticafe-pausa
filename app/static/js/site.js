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
  const mainNav = document.getElementById('mainNav');
  if (menuToggle && mainNav) {
    menuToggle.addEventListener('click', () => {
      const opened = mainNav.classList.toggle('menu-open');
      menuToggle.setAttribute('aria-expanded', String(opened));
    });
  }
  });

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
    button.addEventListener('click', () => {
      activeFilter = button.dataset.filter;
      filterButtons.forEach((item) => item.classList.toggle('active', item === button));
      filterCatalog();
    });
  });
  search?.addEventListener('input', filterCatalog);
})();
