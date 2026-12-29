// Moves the rain on the map of the flood example. All numbers were worked out by the example's program.
for (const figure of document.querySelectorAll('[data-flood]')) {
	const { rain, runoff, houses } = JSON.parse(figure.querySelector('script').textContent);
	const all = (name) => figure.querySelectorAll(`[data-${name}]`);
	const one = (name, i) => figure.querySelector(`[data-${name}="${i}"]`);
	const slider = figure.querySelector('[type=range]');
	const halloween = Number(slider.value);

	const show = (step) => {
		slider.value = step;
		slider.style.setProperty('--at', `${(step / slider.max) * 100}%`);
		slider.setAttribute('aria-valuetext', `${rain[step]} mm`);
		figure.querySelector('[data-rain]').textContent = rain[step];
		figure.querySelector('[data-runoff]').textContent = runoff[step];
		for (const path of all('wet')) path.classList.toggle('on', Number(path.dataset.wet) <= step);
		houses.forEach(({ flow, water, free }, i) => {
			one('house', i).classList.toggle('cut', !free[step]);
			const state = one('state', i);
			if (!state) return;
			state.textContent = free[step] ? 'free to go' : 'cut off';
			state.classList.toggle('cut', !free[step]);
			one('flow', i).textContent = flow[step].toFixed(1);
			one('water', i).textContent = water[step].toFixed(2);
		});
	};
	const pick = (i) => {
		if (!one('pick', i)) return;
		for (const land of all('land')) land.classList.toggle('on', land.dataset.land === String(i));
		for (const button of all('pick')) button.setAttribute('aria-pressed', button.dataset.pick === String(i));
		for (const why of all('why')) why.hidden = why.dataset.why !== String(i);
	};

	let playing;
	slider.addEventListener('input', () => { clearInterval(playing); show(Number(slider.value)); });
	for (const button of all('pick')) button.addEventListener('click', () => pick(button.dataset.pick));
	for (const house of all('house')) house.addEventListener('click', () => pick(house.dataset.house));
	figure.querySelector('[data-soil]').addEventListener('change', (event) => figure.classList.toggle('soil-on', event.target.checked));
	show(halloween);

	// The storm of Halloween, once, when the map is first seen.
	if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
		new IntersectionObserver(([entry], watch) => {
			if (!entry.isIntersecting) return;
			watch.disconnect();
			let step = 0;
			show(0);
			playing = setInterval(() => (step < halloween ? show(++step) : clearInterval(playing)), 280);
		}, { threshold: 0.4 }).observe(figure);
	}
}
