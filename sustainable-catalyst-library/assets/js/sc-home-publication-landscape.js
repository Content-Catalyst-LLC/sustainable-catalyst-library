(() => {
    const boot = root => {
        const views = [...root.querySelectorAll('[data-sc-kl-view]')];
        const play = root.querySelector('[data-play]');
        const motion = matchMedia('(prefers-reduced-motion: reduce)');
        const drawer = root.querySelector('.sc-hpl__inspector');
        const narrow = matchMedia('(max-width: 760px)');
        if (narrow.matches) drawer.open = false;
        let timer;
        let paused = motion.matches;
        let advancing = false;
        const schedule = () => {
            clearTimeout(timer);
            if (!paused && !motion.matches && !document.hidden && !root.matches(':hover,:focus-within')) {
                timer = setTimeout(() => change(1), 12000);
            }
        };
        const update = () => {
            play.disabled = motion.matches;
            play.textContent = motion.matches ? 'Rotation off for reduced motion' : paused ? 'Resume rotation' : 'Pause rotation';
            schedule();
        };
        const change = step => {
            const current = views.findIndex(view => view.classList.contains('is-active'));
            advancing = true;
            views[(current + step + views.length) % views.length].click();
            advancing = false;
            schedule();
        };
        const pause = () => {
            paused = true;
            update();
        };
        views.forEach(view => view.addEventListener('click', () => {
            views.forEach(tab => tab.setAttribute('aria-pressed', String(tab === view)));
            if (!advancing) pause();
            const isCanvas = view.dataset.scKlView === 'knowledge-terrain-4d';
            const isMatrix = view.dataset.scKlView === 'relationship-matrix';
            root.querySelectorAll('[data-sc-kl-zoom],[data-sc-kl-fit]').forEach(control => {
                control.hidden = isCanvas || isMatrix;
            });
        }));
        root.querySelector('[data-prev]').addEventListener('click', () => { pause(); change(-1); });
        root.querySelector('[data-next]').addEventListener('click', () => { pause(); change(1); });
        play.addEventListener('click', () => { paused = !paused; update(); });
        root.addEventListener('pointerdown', event => { if (event.target !== play) pause(); });
        root.addEventListener('keydown', event => { if (event.target !== play && event.key !== 'Tab') pause(); });
        root.addEventListener('focusin', schedule);
        root.addEventListener('focusout', () => setTimeout(schedule, 0));
        root.addEventListener('pointerenter', schedule);
        root.addEventListener('pointerleave', schedule);
        document.addEventListener('visibilitychange', schedule);
        motion.addEventListener('change', () => { if (motion.matches) paused = true; update(); });
        const inspector = drawer.querySelector('[data-sc-kl-inspector]');
        new MutationObserver(() => {
            if (narrow.matches && inspector.querySelector('h3')) drawer.open = true;
        }).observe(inspector, {childList: true});
        root.querySelectorAll('[data-controls],[data-rotation],[data-tools]').forEach(element => { element.hidden = false; });
        update();
    };
    document.querySelectorAll('[data-sc-hpl]').forEach(root => {
        if (root.dataset.scKlReady === '1') boot(root);
        else root.addEventListener('sc-library-landscape-ready', () => boot(root), {once: true});
    });
})();
