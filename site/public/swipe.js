// Says so, where a drawing or a table goes on beyond the edge of the screen.
for (const wide of document.querySelectorAll('.drawing, .sl-markdown-content table')) {
	if (wide.closest('.fig') || wide.scrollWidth <= wide.clientWidth + 8) continue;
	const hint = document.createElement('p');
	hint.className = 'swipe not-content';
	hint.textContent = 'Swipe to see the rest →';
	wide.after(hint);
	wide.addEventListener('scroll', () => hint.remove(), { once: true, passive: true });
}
