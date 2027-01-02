const $ = (s) => document.querySelector(s);
const ce = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
};
const state = {
  manifest: null, puzzle: null, entry: null, selected: null, activeCell: null,
  letters: {}, solved: new Set(), revealed: new Set(), hints: 0,
  replayToken: 0, log: null, baseline: null, profile: null,
  startedAt: null, completedAt: null, clock: null,
};
const names = {
  sports_fan: 'Sports fan',
  entertainment_fan: 'Entertainment fan',
  current_affairs_fan: 'Current affairs fan',
};
const distance = (s) => Math.max(0, 5 - s, s - 6);
const mean = (a) => a.reduce((x, y) => x + y, 0) / a.length;
async function json(path) {
  if (!path) return null;
  const r = await fetch(path, { cache: 'no-store' });
  if (!r.ok) throw Error(path + ': HTTP ' + r.status);
  return r.json();
}
function key(r, c) { return r + ',' + c; }
function cellsFor(w) {
  return Array.from({ length: w.answer.length }, (_, i) => [
    w.row - 1 + (w.direction === 'down' ? i : 0),
    w.col - 1 + (w.direction === 'across' ? i : 0),
  ]);
}
function wordsAt(r, c) {
  return state.puzzle.words.filter((w) => cellsFor(w).some((cell) => cell[0] === r && cell[1] === c));
}
function resolvedCount() { return new Set([...state.solved, ...state.revealed]).size; }
function elapsedSeconds() {
  if (!state.startedAt) return 0;
  return Math.floor(((state.completedAt || Date.now()) - state.startedAt) / 1000);
}
function updateStats() {
  const seconds = elapsedSeconds();
  $('#timer').textContent = String(Math.floor(seconds / 60)).padStart(2, '0') + ':' + String(seconds % 60).padStart(2, '0');
  $('#hint-count').textContent = String(state.hints);
  $('#reveal-count').textContent = String(state.revealed.size);
  if (state.puzzle) $('#progress').textContent = resolvedCount() + ' / ' + state.puzzle.words.length + ' resolved';
}
function startClock() {
  if (state.startedAt || state.completedAt) return;
  state.startedAt = Date.now();
  state.clock = setInterval(updateStats, 1000);
  updateStats();
}
function stopClockIfDone() {
  if (!state.puzzle || resolvedCount() < state.puzzle.words.length || state.completedAt) return;
  state.completedAt = Date.now();
  clearInterval(state.clock);
  updateStats();
  feedback('Puzzle complete in ' + $('#timer').textContent + ' · ' + state.solved.size + ' solved · ' + state.revealed.size + ' revealed · ' + state.hints + ' hints.');
}
function gridButton(cell) {
  if (!cell || !state.puzzle) return null;
  return $('#crossword-grid').children[cell[0] * state.puzzle.grid[0].length + cell[1]] || null;
}
function focusCell(cell) {
  if (!cell) return;
  state.activeCell = key(cell[0], cell[1]);
  const grid = $('#crossword-grid');
  grid.querySelectorAll('.cell').forEach((button) => {
    button.classList.toggle('current', button.dataset.key === state.activeCell);
    button.tabIndex = button.dataset.key === state.activeCell ? 0 : -1;
  });
  gridButton(cell)?.focus();
}
function pickCellInWord(word, preferBlank) {
  const cells = cellsFor(word);
  if (preferBlank) {
    const blank = cells.find(([r, c]) => !state.letters[key(r, c)]);
    if (blank) return blank;
  }
  return cells[0];
}
function selectWord(id, focus = null) {
  state.selected = state.puzzle.words.find((w) => w.id === id) || null;
  const target = focus || (state.selected ? pickCellInWord(state.selected, true) : null);
  state.activeCell = target ? key(target[0], target[1]) : null;
  renderGrid();
  renderClues();
  renderSource();
  gridButton(target)?.focus();
}
function renderGrid() {
  const grid = $('#crossword-grid');
  grid.replaceChildren();
  if (!state.puzzle) return;
  const starts = new Map();
  for (const w of state.puzzle.words) starts.set(key(w.row - 1, w.col - 1), w.id.replace(/\D/g, ''));
  const selectedCells = new Set(state.selected ? cellsFor(state.selected).map(([r, c]) => key(r, c)) : []);
  state.puzzle.grid.forEach((row, r) => [...row].forEach((ch, c) => {
    const k = key(r, c);
    const b = ce('button', 'cell' + (ch === '#' ? ' block' : '') +
      (selectedCells.has(k) ? ' selected' : '') +
      (state.solved.size && wordsAt(r, c).some((w) => state.solved.has(w.id)) ? ' solved' : '') +
      (state.revealed.size && wordsAt(r, c).some((w) => state.revealed.has(w.id)) ? ' revealed' : '') +
      (state.activeCell === k ? ' current' : ''), state.letters[k] || '');
    b.type = 'button';
    b.dataset.key = k;
    b.setAttribute('role', 'gridcell');
    b.setAttribute('aria-label', ch === '#' ? 'Blocked cell' : 'Row ' + (r + 1) + ', column ' + (c + 1) + (starts.has(k) ? ', clue ' + starts.get(k) : ''));
    b.tabIndex = state.activeCell === k ? 0 : -1;
    if (ch === '#') b.disabled = true;
    else {
      if (starts.has(k)) b.append(ce('span', 'number', starts.get(k)));
      b.addEventListener('click', () => {
        const options = wordsAt(r, c);
        let chosen = state.selected && options.some((w) => w.id === state.selected.id) ? state.selected : options[0];
        if (state.selected && state.activeCell === k && options.length > 1) chosen = options.find((w) => w.id !== state.selected.id) || chosen;
        if (chosen) selectWord(chosen.id, [r, c]);
      });
    }
    grid.append(b);
  }));
  updateStats();
}
function renderClues() {
  const root = $('#clue-list');
  root.replaceChildren();
  if (!state.puzzle) return;
  for (const direction of ['across', 'down']) {
    const group = ce('div', 'clue-group');
    group.append(ce('h3', '', direction === 'across' ? 'Across' : 'Down'));
    for (const w of state.puzzle.words.filter((x) => x.direction === direction)) {
      const done = state.solved.has(w.id) || state.revealed.has(w.id);
      const row = ce('button', 'clue-row' + (state.selected?.id === w.id ? ' active' : '') + (done ? ' done' : ''));
      row.type = 'button';
      row.append(ce('span', 'clue-id', w.id), ce('span', 'clue-copy', w.clue));
      row.lastChild.append(ce('small', '', String(w.topic || 'other').replaceAll('_', ' ') + ' · ' + w.answer.length + ' letters'));
      row.onclick = () => selectWord(w.id);
      group.append(row);
    }
    root.append(group);
  }
}
function realArticleUrl(raw) {
  try {
    const url = new URL(raw);
    const host = url.hostname.toLowerCase();
    return ['https:', 'http:'].includes(url.protocol) && host !== 'example.com' && !host.endsWith('.example.com') && host !== 'localhost';
  } catch (_) { return false; }
}
function renderSource() {
  const root = $('#source-panel');
  root.replaceChildren(ce('div', 'eyebrow', 'FROM THE NEWS'));
  if (!state.selected) {
    root.append(ce('p', '', 'Select a clue to inspect its source article.'));
    return;
  }
  const word = state.selected;
  const source = word.source || {};
  root.append(ce('h3', '', source.title || 'Source headline unavailable'));
  const meta = ce('div', 'source-meta');
  meta.append(ce('span', '', source.published_date || state.puzzle.news_date || 'Date unavailable'));
  meta.append(ce('span', 'source-topic', String(word.topic || 'other').replaceAll('_', ' ')));
  root.append(meta);
  if (realArticleUrl(source.url)) {
    const link = ce('a', 'source-link', 'Read original article ↗');
    link.href = source.url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    root.append(link);
  } else {
    root.append(ce('p', 'source-unavailable', source.url ? 'This fixture has an illustrative URL; no article link is shown.' : 'No article URL was included in this puzzle.'));
  }
}
function wordText(w) { return cellsFor(w).map(([r, c]) => state.letters[key(r, c)] || '').join(''); }
function feedback(text) { $('#game-message').textContent = text; }
function nextOpenWord(current) {
  const list = state.puzzle.words.filter((w) => w.direction === current.direction);
  const at = list.findIndex((w) => w.id === current.id);
  for (let offset = 1; offset <= list.length; offset++) {
    const candidate = list[(at + offset) % list.length];
    if (!state.solved.has(candidate.id) && !state.revealed.has(candidate.id)) return candidate;
  }
  return state.puzzle.words.find((w) => !state.solved.has(w.id) && !state.revealed.has(w.id)) || null;
}
function advanceToNextWord(current) {
  const next = nextOpenWord(current);
  if (next) selectWord(next.id, pickCellInWord(next, true));
  else { renderGrid(); renderClues(); renderSource(); stopClockIfDone(); }
}
function typeLetter(letter) {
  if (!state.selected || state.completedAt) return;
  startClock();
  const cells = cellsFor(state.selected);
  let index = cells.findIndex(([r, c]) => key(r, c) === state.activeCell);
  if (index < 0) index = cells.findIndex(([r, c]) => !state.letters[key(r, c)]);
  if (index < 0) index = 0;
  const [r, c] = cells[index];
  state.letters[key(r, c)] = letter.toUpperCase();
  state.activeCell = key(r, c);
  const selected = state.selected;
  renderGrid();
  const nextCell = cells[index + 1];
  if (nextCell) focusCell(nextCell);
  else advanceToNextWord(selected);
}
function eraseLetter() {
  if (!state.selected) return;
  const cells = cellsFor(state.selected);
  let index = cells.findIndex(([r, c]) => key(r, c) === state.activeCell);
  if (index < 0) index = 0;
  if (!state.letters[key(...cells[index])] && index > 0) index -= 1;
  const [r, c] = cells[index];
  if (!state.solved.has(state.selected.id) && !state.revealed.has(state.selected.id)) delete state.letters[key(r, c)];
  renderGrid();
  focusCell([r, c]);
}
function moveArrow(dr, dc) {
  if (!state.activeCell || !state.puzzle) return;
  let [r, c] = state.activeCell.split(',').map(Number);
  const nr = r + dr, nc = c + dc;
  if (nr < 0 || nc < 0 || nr >= state.puzzle.grid.length || nc >= state.puzzle.grid[0].length || state.puzzle.grid[nr][nc] === '#') return;
  const direction = dc ? 'across' : 'down';
  const options = wordsAt(nr, nc);
  const nextWord = options.find((w) => w.direction === direction) || options.find((w) => w.id === state.selected?.id) || options[0];
  if (nextWord) selectWord(nextWord.id, [nr, nc]);
}
function handleKey(e) {
  if (!state.selected || !$('#gameplay').classList.contains('active')) return;
  if (e.target.matches('select,button:not(.cell)')) return;
  if (e.key === 'ArrowRight') { e.preventDefault(); moveArrow(0, 1); }
  else if (e.key === 'ArrowLeft') { e.preventDefault(); moveArrow(0, -1); }
  else if (e.key === 'ArrowDown') { e.preventDefault(); moveArrow(1, 0); }
  else if (e.key === 'ArrowUp') { e.preventDefault(); moveArrow(-1, 0); }
  else if (e.key === 'Backspace') { e.preventDefault(); eraseLetter(); }
  else if (/^[a-z]$/i.test(e.key) && e.target.matches('.cell')) { e.preventDefault(); typeLetter(e.key); }
}
function buildMobileKeyboard() {
  const keyboard = $('#mobile-keyboard');
  keyboard.replaceChildren();
  for (const letter of 'QWERTYUIOPASDFGHJKLZXCVBNM') {
    const b = ce('button', 'key-button', letter);
    b.type = 'button';
    b.onclick = () => typeLetter(letter);
    keyboard.append(b);
  }
  const back = ce('button', 'key-button key-wide', '⌫');
  back.type = 'button';
  back.setAttribute('aria-label', 'Backspace');
  back.onclick = eraseLetter;
  keyboard.append(back);
}
function populatePersona() {
  const box = $('#persona-select');
  box.replaceChildren();
  for (const p of state.puzzle.plays || []) {
    const option = ce('option', '', names[p.persona] || p.persona);
    option.value = p.persona;
    box.append(option);
  }
  renderReplay(false);
}
function attemptCard(a, index, word) {
  const solved = a.guess?.trim().toUpperCase() === word?.answer;
  const card = ce('div', 'attempt ' + (solved ? '' : 'miss'));
  card.append(ce('span', '', String(index + 1).padStart(2, '0')), ce('strong', '', a.word),
    ce('span', '', a.guess ? 'Guessed ' + a.guess : 'No guess submitted'),
    ce('span', 'pill', solved ? 'SOLVED' : 'MISSED'));
  return card;
}
function renderReplay(animate) {
  const p = state.puzzle.plays?.find((x) => x.persona === $('#persona-select').value);
  state.replayToken++;
  const token = state.replayToken;
  const timeline = $('#timeline');
  timeline.replaceChildren();
  if (!p) { $('#sim-state').textContent = 'No recorded player simulation for this puzzle.'; return; }
  $('#sim-state').textContent = 'Recorded ' + (state.entry.kind === 'sample' ? 'illustrative sample' : 'simulation') +
    ' · ' + p.words_solved + '/8 solved · ' + (p.gave_up ? 'abandoned after miss limit' : 'completed all attempts');
  const records = p.attempts || [];
  const show = (i) => {
    if (token !== state.replayToken) return;
    if (i < records.length) {
      const a = records[i];
      timeline.append(attemptCard(a, i, state.puzzle.words.find((w) => w.id === a.word)));
      if (animate) setTimeout(() => show(i + 1), 500);
    } else {
      for (const id of p.unattempted_words || []) {
        const card = ce('div', 'attempt unattempted');
        card.append(ce('span', '', '—'), ce('strong', '', id), ce('span', '', 'No attempt after abandonment'), ce('span', 'pill', 'UNATTEMPTED'));
        timeline.append(card);
      }
    }
  };
  if (animate) show(0);
  else { records.forEach((a, i) => timeline.append(attemptCard(a, i, state.puzzle.words.find((w) => w.id === a.word)))); show(records.length); }
}
function metricCard(title, body) {
  const card = ce('div', 'metric-card');
  card.append(ce('h3', '', title), body);
  return card;
}
function renderAnalytics() {
  const root = $('#analytics-content');
  root.replaceChildren();
  const grid = ce('div', 'analytics-grid');
  root.append(grid);
  const plays = state.puzzle.plays || [];
  if (plays.length) {
    const bars = ce('div');
    for (const p of plays) {
      const row = ce('div', 'chart-row');
      row.append(ce('span', '', names[p.persona] || p.persona));
      const track = ce('div', 'bar-track');
      track.append(ce('div', 'target'));
      const bar = ce('div', 'bar');
      bar.style.width = Math.min(8, p.words_solved) / 8 * 100 + '%';
      track.append(bar);
      row.append(track, ce('strong', '', p.words_solved + '/8'));
      bars.append(row);
    }
    bars.append(ce('p', 'subtle', 'Shaded range marks the 5–6 target. Scores are from the selected puzzle’s recorded plays.'));
    grid.append(metricCard('Words solved by persona', bars));
    const box = ce('div');
    box.append(ce('div', 'big-number', mean(plays.map((p) => distance(p.words_solved))).toFixed(2)),
      ce('p', 'subtle', 'Mean distance from target interval [5, 6] for this puzzle.'));
    grid.append(metricCard('Calibration loss', box));
  } else grid.append(ce('div', 'empty-card', 'No play records in this puzzle.'));
  if (state.baseline?.rows?.length) {
    const box = ce('div');
    const a = state.baseline.aggregate || {};
    box.append(ce('div', 'big-number', Number(a.learned_minus_frozen).toFixed(2)),
      ce('p', 'subtle', 'Learned minus frozen mean loss; negative favors the learned creator.'));
    for (const row of state.baseline.rows) box.append(ce('div', 'chart-row', row.date + ' · ' + row.creator + ': loss ' + Number(row.loss).toFixed(2)));
    grid.append(metricCard('Held-out comparison', box));
  } else {
    const box = ce('div', 'empty-card');
    box.append(ce('strong', '', 'No held-out baseline results yet'),
      ce('span', '', 'Run the frozen baseline evaluation and publish its JSON to compare learned and frozen creators.'));
    grid.append(box);
  }
  const probs = state.profile?.persona_topic_success;
  if (probs) {
    const wrap = ce('div', 'heatmap');
    for (const x of ['', 'Sports', 'Entertainment', 'Current affairs', 'Other']) wrap.append(ce('div', 'head', x));
    for (const [persona, values] of Object.entries(probs)) {
      wrap.append(ce('div', 'head', names[persona] || persona));
      for (const topic of ['sports', 'entertainment', 'current_affairs', 'other']) {
        const v = Number(values[topic]);
        const cell = ce('div', '', Number.isFinite(v) ? v.toFixed(2) : '—');
        cell.style.background = Number.isFinite(v) ? 'rgba(67,139,98,' + (.12 + .65 * v) + ')' : '#f4f5f2';
        wrap.append(cell);
      }
    }
    grid.append(metricCard('Persona–topic success profile', wrap));
  } else {
    const box = ce('div', 'empty-card');
    box.append(ce('strong', '', 'No learned profile published'),
      ce('span', '', 'The heatmap appears when the persistent training profile is included in the manifest.'));
    grid.append(box);
  }
  if (state.log?.length) {
    const box = ce('div');
    for (const x of state.log) {
      const m = x.metric?.loss;
      box.append(ce('div', 'chart-row', 'Round ' + (x.round || '?') + ' · ' + (x.news_date || '?') + ' · loss ' + (Number.isFinite(m) ? m.toFixed(2) : '—')));
    }
    grid.append(metricCard('Training rounds', box));
  } else {
    const box = ce('div', 'empty-card');
    box.append(ce('strong', '', 'No training log published'),
      ce('span', '', 'No experimental improvement is claimed until training artifacts are published.'));
    grid.append(metricCard('Training rounds', box));
  }
}
async function loadPuzzle() {
  state.replayToken++;
  state.entry = state.manifest.puzzles.find((p) => p.id === $('#puzzle-select').value);
  if (!state.entry) return;
  state.puzzle = await json(state.entry.path);
  resetGame();
  $('#data-badge').textContent = state.entry.kind === 'sample' ? 'Illustrative sample' : 'Recorded artifact';
  $('#data-badge').classList.toggle('sample', state.entry.kind === 'sample');
  $('#puzzle-meta').textContent = (state.puzzle.news_date || 'Undated') + ' · ' + state.puzzle.words.length + ' answers';
  feedback('Select a clue to begin.');
  renderGrid(); renderClues(); renderSource(); populatePersona(); renderAnalytics();
}
function resetGame() {
  clearInterval(state.clock);
  state.selected = null; state.activeCell = null; state.letters = {};
  state.solved = new Set(); state.revealed = new Set(); state.hints = 0;
  state.startedAt = null; state.completedAt = null; state.clock = null;
}
async function init() {
  state.manifest = await json('./manifest.json');
  const select = $('#puzzle-select');
  for (const entry of state.manifest.puzzles || []) {
    const option = ce('option', '', entry.label);
    option.value = entry.id;
    select.append(option);
  }
  select.onchange = () => loadPuzzle().catch(showError);
  [state.log, state.baseline, state.profile] = await Promise.all([
    state.manifest.improvement_log, state.manifest.baseline_results, state.manifest.profile,
  ].map((p) => json(p).catch(() => null)));
  if ((state.manifest.puzzles || []).length) await loadPuzzle();
  else {
    $('#data-badge').textContent = 'No artifacts';
    $('#puzzle-meta').textContent = 'No seed data loaded · select a generated JSON file to test';
    $('#analytics-content').append(ce('div', 'empty-card', 'No recorded analytics yet. Load a puzzle JSON with plays, or publish real run artifacts through the manifest.'));
  }
}
$('#puzzle-upload').onchange = async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  try {
    const puzzle = JSON.parse(await file.text());
    if (!Array.isArray(puzzle.grid) || !Array.isArray(puzzle.words)) throw Error('Expected generated puzzle JSON with grid and words.');
    state.entry = { kind: 'local', label: file.name };
    state.puzzle = puzzle;
    resetGame();
    $('#data-badge').textContent = 'Local file';
    $('#puzzle-meta').textContent = (puzzle.news_date || 'Undated') + ' · ' + puzzle.words.length + ' answers · not published';
    feedback('Select a clue to begin.');
    renderGrid(); renderClues(); renderSource(); populatePersona(); renderAnalytics();
  } catch (err) { showError(err); }
};
function showError(e) { $('#puzzle-meta').textContent = 'Data error: ' + e.message; }
document.querySelectorAll('.tab').forEach((b) => b.onclick = () => {
  document.querySelectorAll('.tab,.panel').forEach((x) => x.classList.remove('active'));
  b.classList.add('active');
  $('#' + b.dataset.tab).classList.add('active');
});
$('#check-word').onclick = () => {
  const w = state.selected;
  if (!w) return feedback('Select a clue first.');
  startClock();
  if (wordText(w).toUpperCase() === w.answer) {
    state.solved.add(w.id); state.revealed.delete(w.id);
    feedback(w.id + ' solved.');
    renderGrid(); renderClues(); renderSource();
    stopClockIfDone();
    if (!state.completedAt) advanceToNextWord(w);
  } else feedback('That answer is not correct yet. Your letters remain so you can revise them.');
};
$('#clear-word').onclick = () => {
  if (!state.selected) return;
  for (const [r, c] of cellsFor(state.selected)) if (!wordsAt(r, c).some((w) => state.solved.has(w.id))) delete state.letters[key(r, c)];
  state.revealed.delete(state.selected.id);
  renderGrid(); renderClues(); feedback('Selected word cleared.');
};
$('#hint-letter').onclick = () => {
  if (!state.selected) return feedback('Select a clue first.');
  if (state.solved.has(state.selected.id)) return feedback('That word is already solved.');
  startClock();
  const cells = cellsFor(state.selected);
  const target = cells.find(([r, c]) => key(r, c) === state.activeCell && state.letters[key(r, c)] !== state.selected.answer[cells.findIndex((x) => x[0] === r && x[1] === c)]);
  const cell = target || cells.find(([r, c], i) => state.letters[key(r, c)] !== state.selected.answer[i]);
  if (!cell) return feedback('That word is already filled correctly.');
  const index = cells.findIndex((x) => x[0] === cell[0] && x[1] === cell[1]);
  state.letters[key(...cell)] = state.selected.answer[index];
  state.hints++;
  renderGrid(); focusCell(cell);
  feedback('Letter revealed. Hint used: ' + state.hints + '.');
};
$('#reveal-word').onclick = () => {
  if (!state.selected) return feedback('Select a clue first.');
  if (state.solved.has(state.selected.id)) return feedback('That word is already solved.');
  startClock();
  const w = state.selected;
  cellsFor(w).forEach(([r, c], i) => state.letters[key(r, c)] = w.answer[i]);
  state.revealed.add(w.id);
  renderGrid(); renderClues(); renderSource();
  feedback(w.id + ' revealed.');
  stopClockIfDone();
  if (!state.completedAt) advanceToNextWord(w);
};
$('#persona-select').onchange = () => renderReplay(false);
$('#replay').onclick = () => renderReplay(true);
document.addEventListener('keydown', handleKey);
buildMobileKeyboard();
init().catch(showError);

