/* ============================================================
   English Daily — Casual Native Phrases, Quick Response,
   Pronunciation Check (Web Speech API) & 3-Turn Mini Dialogues
   ============================================================ */

const STORAGE_LAST_LANG = 'world_daily_last_lang_v1';
const DEFAULT_SERIES_CATALOG = {
  daily: {
    id: 'daily',
    shortLabel: '日常編',
    label: '日常フレーズ編',
    icon: '💬',
    badge: '',
    desc: '学校英語を省いた、毎日すぐ使えるリアルな日常会話'
  },
  travel: {
    id: 'travel',
    shortLabel: '旅行・トラブル編',
    label: '旅行・緊急サバイバル編',
    icon: '✈️',
    badge: '',
    desc: '空港・ホテル・食事・病院・紛失など旅先の必須＆緊急対応フレーズ'
  },
  food: {
    id: 'food',
    shortLabel: 'グルメ・カフェ編',
    label: 'グルメ・カフェ・ローカル食編',
    icon: '☕',
    badge: '',
    desc: 'カフェ・ダイナー・屋台・バーでの注文や感想など食の定番フレーズ'
  },
  casual: {
    id: 'casual',
    shortLabel: '会話・本音編',
    label: 'ネイティブ会話・本音編',
    icon: '🗣️',
    badge: '',
    desc: '相づち・会話のつなぎ・感情の本音・やんわり断る表現などリアルな口語会話'
  },
  movie: {
    id: 'movie',
    shortLabel: '映画・ドラマ編',
    label: '映画・ドラマ定番ワンフレーズ編',
    icon: '🎬',
    badge: '',
    desc: '洋画・海外ドラマで頻出し、そのまま日常会話にも使える名シーン定番表現'
  }
};

function storageKey(kind) {
  const id = (state.currentLang && state.currentLang.id) || 'en';
  const series = state.currentSeries || 'daily';
  if (series === 'daily') return `world_daily_${id}_${kind}_v1`;
  return `world_daily_${id}_${series}_${kind}_v1`;
}

const SpeechRec = typeof window !== 'undefined'
  ? (window.SpeechRecognition || window.webkitSpeechRecognition || null)
  : null;
const speechSynthOk = typeof window !== 'undefined' && 'speechSynthesis' in window;

const state = {
  isAllLangMode: false,
  areas: [],
  activeAreaId: '',
  languages: [],
  currentLang: null,
  seriesCatalog: {},
  currentSeries: 'daily',
  langCache: {},
  mode: 'phrases', // 'phrases' | 'quick' | 'pronounce' | 'dialogue'
  scenes: [],
  sceneMap: {},
  phrases: [],
  basics: [],
  basicsOpen: false,
  dialogues: [],
  // Filters
  selectedScene: 'all',
  searchQuery: '',
  hideMastered: false,
  // Persistence
  mastered: new Set(),
  bestScores: {},
  completedDialogues: new Set(),
  // Audio TTS
  voices: [],
  selectedVoiceName: '',
  speechRate: 0.95,
  isPlayingAll: false,
  activePhraseId: null,
  // Speech Recognition
  recognition: null,
  isListening: false,
  listeningContext: null, // 'quick' | 'pronounce' | 'dialogue'
  // Quick Response Mode
  quickScene: 'all',
  quickTimerSec: 5,
  quickInputMode: 'voice', // 'voice' | 'silent'
  quickUnmasteredOnly: false,
  quickQueue: [],
  quickIndex: 0,
  quickRevealed: false,
  quickEval: null,
  quickCleared: 0,
  quickWrongIds: new Set(),
  quickTimerHandle: null,
  quickTimeLeftMs: 0,
  // Pronunciation Dojo
  pronounceScene: 'all',
  pronounceUnmasteredOnly: false,
  pronounceQueue: [],
  pronounceIndex: 0,
  pronounceEval: null,
  // Mini Dialogue
  selectedDialogueId: 'cafe-order',
  dialogueHint: 'full', // 'full' | 'initials' | 'none'
  dialogueInputMode: 'voice', // 'voice' | 'silent'
  dialogueTurnIndex: 0,
  dialogueFinished: false,
  dialogueEval: null,
  dialogueHistory: []
};

// -------------------- Storage --------------------
function loadStorage() {
  state.mastered = new Set();
  state.bestScores = {};
  state.completedDialogues = new Set();
  try {
    const m = localStorage.getItem(storageKey('mastered'));
    if (m) state.mastered = new Set(JSON.parse(m));
    const s = localStorage.getItem(storageKey('scores'));
    if (s) state.bestScores = JSON.parse(s);
    const d = localStorage.getItem(storageKey('dialogues'));
    if (d) state.completedDialogues = new Set(JSON.parse(d));
  } catch (_) {}
}

function saveStorage() {
  try {
    localStorage.setItem(storageKey('mastered'), JSON.stringify([...state.mastered]));
    localStorage.setItem(storageKey('scores'), JSON.stringify(state.bestScores));
    localStorage.setItem(storageKey('dialogues'), JSON.stringify([...state.completedDialogues]));
  } catch (_) {}
}

// -------------------- Toast --------------------
let toastTimer = null;
function showToast(msg) {
  const el = document.getElementById('toast');
  if (!el) return;
  el.textContent = msg;
  el.classList.remove('hidden');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add('hidden'), 2400);
}

// -------------------- Text Normalization & Pronunciation Scoring --------------------
const CONTRACTIONS = [
  [/\bi'm\b/g, 'i am'],
  [/\byou're\b/g, 'you are'],
  [/\bwe're\b/g, 'we are'],
  [/\bthey're\b/g, 'they are'],
  [/\bhe's\b/g, 'he is'],
  [/\bshe's\b/g, 'she is'],
  [/\bit's\b/g, 'it is'],
  [/\bthat's\b/g, 'that is'],
  [/\bwhat's\b/g, 'what is'],
  [/\bwhere's\b/g, 'where is'],
  [/\bhow's\b/g, 'how is'],
  [/\bi'll\b/g, 'i will'],
  [/\bi'd\b/g, 'i would'],
  [/\blet's\b/g, 'let us'],
  [/\bdon't\b/g, 'do not'],
  [/\bdoesn't\b/g, 'does not'],
  [/\bcan't\b/g, 'can not'],
  [/\bwon't\b/g, 'will not'],
  [/\bgonna\b/g, 'going to'],
  [/\bwanna\b/g, 'want to'],
  [/\bkinda\b/g, 'kind of'],
  [/\bgotcha\b/g, 'got you'],
  [/\bthanks\b/g, 'thank you']
];

function normalizeText(str) {
  let s = (str || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[’‘`]/g, "'")
    .replace(/[^\uAC00-\uD7A3\u1100-\u11FF\u3130-\u318F\u4E00-\u9FFF\u3400-\u4DBF\u0E00-\u0E7F\u1780-\u17FFa-z0-9'\s]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
  if (state.currentLang && state.currentLang.id === 'en') {
    for (const [re, rep] of CONTRACTIONS) {
      s = s.replace(re, rep);
    }
  }
  return s.replace(/'/g, '').replace(/\s+/g, ' ').trim();
}

function stripSpaces(str) {
  return normalizeText(str).replace(/\s+/g, '');
}

function levenshtein(a, b) {
  const m = a.length;
  const n = b.length;
  const dp = Array.from({ length: m + 1 }, () => new Array(n + 1).fill(0));
  for (let i = 0; i <= m; i++) dp[i][0] = i;
  for (let j = 0; j <= n; j++) dp[0][j] = j;
  for (let i = 1; i <= m; i++) {
    for (let j = 1; j <= n; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      dp[i][j] = Math.min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost);
    }
  }
  return dp[m][n];
}

function evaluateSpeech(targetEn, spokenRaw, acceptList = []) {
  const rawTokens = targetEn
    .replace(/[’‘`]/g, "'")
    .split(/\s+/)
    .filter(Boolean);

  const spokenNorm = normalizeText(spokenRaw);
  const spokenWords = spokenNorm ? spokenNorm.split(' ') : [];

  // Build normalized token comparison for each display word in targetEn
  const usedIdx = new Set();
  const wordResults = rawTokens.map(displayWord => {
    const normPiece = normalizeText(displayWord);
    const subWords = normPiece ? normPiece.split(' ') : [];
    if (!subWords.length) {
      return { word: displayWord, status: 'ok' };
    }

    let matchedCount = 0;
    let closeCount = 0;

    for (const sw of subWords) {
      // Exact match
      let foundExact = -1;
      for (let i = 0; i < spokenWords.length; i++) {
        if (!usedIdx.has(i) && spokenWords[i] === sw) {
          foundExact = i;
          break;
        }
      }
      if (foundExact !== -1) {
        usedIdx.add(foundExact);
        matchedCount++;
        continue;
      }
      // Close match (edit distance <= 1 for len>=3, or <=2 for len>=6)
      let foundClose = -1;
      for (let i = 0; i < spokenWords.length; i++) {
        if (usedIdx.has(i)) continue;
        const dist = levenshtein(spokenWords[i], sw);
        const threshold = sw.length >= 6 ? 2 : (sw.length >= 3 ? 1 : 0);
        if (dist <= threshold) {
          foundClose = i;
          break;
        }
      }
      if (foundClose !== -1) {
        usedIdx.add(foundClose);
        closeCount++;
      }
    }

    if (matchedCount === subWords.length) return { word: displayWord, status: 'ok' };
    if (matchedCount + closeCount >= subWords.length) return { word: displayWord, status: 'close' };
    return { word: displayWord, status: 'miss' };
  });

  const total = wordResults.length || 1;
  const points = wordResults.reduce((acc, r) => acc + (r.status === 'ok' ? 1 : r.status === 'close' ? 0.65 : 0), 0);
  let score = Math.round((points / total) * 100);

  // Spacing-insensitive similarity boost (great for Korean, Chinese, Thai, etc.)
  const targetCompact = stripSpaces(targetEn);
  const spokenCompact = stripSpaces(spokenRaw);
  if (targetCompact && spokenCompact && state.currentLang && state.currentLang.scriptType !== 'latin') {
    const distAll = levenshtein(targetCompact, spokenCompact);
    const charSim = Math.max(0, Math.round((1 - distAll / Math.max(targetCompact.length, spokenCompact.length)) * 100));
    if (charSim > score) score = charSim;
  }

  // Check alternative acceptable phrases (especially for dialogues)
  if (acceptList && acceptList.length > 0 && spokenNorm) {
    for (const alt of acceptList) {
      const altNorm = normalizeText(alt);
      if (!altNorm) continue;
      if (spokenCompact.includes(stripSpaces(alt)) || (stripSpaces(alt).includes(spokenCompact) && spokenCompact.length >= 2)) {
        score = Math.max(score, 90);
      } else {
        const altWords = altNorm.split(' ');
        const hit = altWords.filter(w => spokenWords.includes(w)).length;
        const altScore = Math.round((hit / altWords.length) * 100);
        if (altScore > score) score = altScore;
      }
    }
  }

  let level = 'retry';
  let verdict = 'もう少し！コツを見ながらもう一回';
  if (score >= 85) {
    level = 'great';
    verdict = '✨ ネイティブ級！バッチリ通じます';
  } else if (score >= 65) {
    level = 'good';
    verdict = '👍 ちゃんと通じる！あと少しで完璧';
  }

  return {
    spoken: spokenRaw,
    score,
    level,
    verdict,
    wordResults
  };
}

function makeInitialsHint(text) {
  const script = (state.currentLang && state.currentLang.scriptType) || 'latin';
  if (script === 'latin') {
    return (text || '')
      .split(/\s+/)
      .map(w => {
        const chars = Array.from(w);
        if (chars.length <= 1) return w;
        const idx = chars.findIndex(c => /[A-Za-zÀ-ÿ]/.test(c));
        if (idx === -1) return w;
        return chars.slice(0, idx + 1).join('') + '_'.repeat(Math.min(chars.length - idx - 1, 4));
      })
      .join(' ');
  }
  return (text || '')
    .split(/\s+/)
    .map(w => {
      const chars = Array.from(w);
      if (chars.length <= 1) return w;
      return chars[0] + chars.slice(1).map(c => /[?.!,~！？。、，]/.test(c) ? c : '○').join('');
    })
    .join(' ');
}

// -------------------- Speech Synthesis (TTS) --------------------
function loadVoices() {
  if (!speechSynthOk) return;
  const all = window.speechSynthesis.getVoices() || [];
  const speechLang = (state.currentLang && state.currentLang.speechLang) || 'en-US';
  const baseLang = speechLang.split('-')[0].toLowerCase();
  const exactVoices = all.filter(v => v.lang.toLowerCase().replace('_', '-') === speechLang.toLowerCase());
  const familyVoices = all.filter(v => v.lang.toLowerCase().startsWith(baseLang));
  state.voices = exactVoices.length ? exactVoices : (familyVoices.length ? familyVoices : all);

  const sel = document.getElementById('voiceSelect');
  if (!sel) return;
  sel.innerHTML = '';

  const preferredOrder = (state.currentLang && state.currentLang.preferredVoices) || [];
  const sorted = [...state.voices].sort((a, b) => {
    const ia = preferredOrder.findIndex(n => a.name.includes(n));
    const ib = preferredOrder.findIndex(n => b.name.includes(n));
    return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
  });

  sorted.forEach(v => {
    const opt = document.createElement('option');
    opt.value = v.name;
    opt.textContent = `${v.name.replace('Google ', '')} (${v.lang})`;
    sel.appendChild(opt);
  });

  if (sorted.length) {
    sel.value = sorted[0].name;
    state.selectedVoiceName = sorted[0].name;
  } else {
    state.selectedVoiceName = '';
  }
}

let playAllTimerId = null;

function updatePlaybackControls(statusText = '', phraseText = '') {
  const isPlaying = Boolean(state.isPlayingAll);
  document.body.classList.toggle('is-playing-all', isPlaying);

  const bar = document.getElementById('floatingAudioBar');
  const statusEl = document.getElementById('floatingAudioStatus');
  const textEl = document.getElementById('floatingAudioText');
  if (bar) {
    bar.classList.toggle('hidden', !isPlaying);
    if (isPlaying) {
      if (statusEl && statusText) statusEl.textContent = statusText;
      if (textEl) textEl.textContent = phraseText || '';
    }
  }

  const playAllBtn = document.getElementById('playAllBtn');
  if (playAllBtn) {
    playAllBtn.textContent = isPlaying ? '■ 聞き流しを停止' : '▶ 連続聞き流し';
    playAllBtn.classList.toggle('is-playing', isPlaying);
  }
}

function stopAudio() {
  if (playAllTimerId) {
    clearTimeout(playAllTimerId);
    playAllTimerId = null;
  }
  state.isPlayingAll = false;
  state.activePhraseId = null;
  if (speechSynthOk) {
    try { window.speechSynthesis.cancel(); } catch (_) {}
  }
  updatePlayingHighlight();
  updatePlaybackControls();
}

function speakText(text, rateOverride = null, onEnd = null) {
  if (!speechSynthOk) {
    if (onEnd) onEnd();
    return;
  }
  try { window.speechSynthesis.cancel(); } catch (_) {}
  const utter = new SpeechSynthesisUtterance(text);
  utter.lang = (state.currentLang && state.currentLang.speechLang) || 'en-US';
  utter.rate = rateOverride !== null ? rateOverride : state.speechRate;
  const voice = state.voices.find(v => v.name === state.selectedVoiceName);
  if (voice) utter.voice = voice;
  utter.onend = () => { if (onEnd) onEnd(); };
  utter.onerror = () => { if (onEnd) onEnd(); };
  window.speechSynthesis.speak(utter);
}

function updatePlayingHighlight() {
  document.querySelectorAll('.phrase-card, .basic-card').forEach(el => {
    el.classList.toggle('playing', el.dataset.id === state.activePhraseId);
  });
}

function playAllBasics() {
  stopAudio();
  const list = state.basics || [];
  if (!list.length) return;
  state.isPlayingAll = true;
  let idx = 0;

  function playNext() {
    if (!state.isPlayingAll || idx >= list.length) {
      stopAudio();
      return;
    }
    const currentNum = idx + 1;
    const item = list[idx++];
    state.activePhraseId = item.id;
    updatePlayingHighlight();
    updatePlaybackControls(`基本10選を連続再生中 (${currentNum} / ${list.length})`, item.text);
    const card = document.querySelector(`.basic-card[data-id="${item.id}"]`);
    if (card) card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });

    speakText(item.text, state.speechRate, () => {
      if (!state.isPlayingAll) return;
      playAllTimerId = setTimeout(playNext, 850);
    });
  }
  playNext();
}

function playAllFiltered() {
  stopAudio();
  const list = getFilteredPhrases();
  if (!list.length) {
    showToast('再生できるフレーズがありません');
    return;
  }
  state.isPlayingAll = true;
  let idx = 0;

  function playNext() {
    if (!state.isPlayingAll || idx >= list.length) {
      stopAudio();
      return;
    }
    const currentNum = idx + 1;
    const item = list[idx++];
    state.activePhraseId = item.id;
    updatePlayingHighlight();
    updatePlaybackControls(`連続聞き流し中 (${currentNum} / ${list.length})`, item.text);
    const card = document.querySelector(`.phrase-card[data-id="${item.id}"]`);
    if (card) card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });

    speakText(item.text, state.speechRate, () => {
      if (!state.isPlayingAll) return;
      playAllTimerId = setTimeout(playNext, 850);
    });
  }
  playNext();
}

// -------------------- Speech Recognition (Mic) --------------------
function stopListening() {
  if (state.recognition) {
    try { state.recognition.abort(); } catch (_) {}
    state.recognition = null;
  }
  state.isListening = false;
  state.listeningContext = null;
}

function startListening(context, onInterim, onFinal) {
  if (!SpeechRec) {
    showToast('このブラウザは音声認識に非対応です（Chrome / Safari推奨）');
    return;
  }
  stopAudio();
  if (state.isListening) {
    stopListening();
    renderCurrentMode();
    return;
  }

  const rec = new SpeechRec();
  rec.lang = (state.currentLang && state.currentLang.speechLang) || 'en-US';
  rec.interimResults = true;
  rec.maxAlternatives = 3;
  rec.continuous = false;

  state.recognition = rec;
  state.isListening = true;
  state.listeningContext = context;

  let finalTranscript = '';
  let latestInterim = '';

  rec.onresult = event => {
    let interim = '';
    for (let i = event.resultIndex; i < event.results.length; i++) {
      const t = event.results[i][0].transcript;
      if (event.results[i].isFinal) {
        finalTranscript += (finalTranscript ? ' ' : '') + t;
      } else {
        interim += t;
      }
    }
    latestInterim = interim;
    const display = (finalTranscript + ' ' + interim).trim();
    if (onInterim) onInterim(display);
  };

  rec.onerror = event => {
    state.isListening = false;
    state.recognition = null;
    if (event.error === 'not-allowed') {
      showToast('マイクの使用が許可されていません。ブラウザ設定を確認してください');
    } else if (event.error === 'no-speech') {
      showToast('音声が聞き取れませんでした。もう一度話してみてください');
    } else if (event.error !== 'aborted') {
      showToast(`音声認識エラー: ${event.error}`);
    }
    renderCurrentMode();
  };

  rec.onend = () => {
    const resultText = (finalTranscript || latestInterim).trim();
    state.isListening = false;
    state.recognition = null;
    state.listeningContext = null;
    if (resultText && onFinal) {
      onFinal(resultText);
    } else {
      renderCurrentMode();
    }
  };

  try {
    rec.start();
  } catch (e) {
    state.isListening = false;
    state.recognition = null;
    showToast('マイクの起動に失敗しました');
  }
}

// -------------------- Data Helpers --------------------
function getFilteredPhrases() {
  const q = state.searchQuery.trim().toLowerCase();
  return state.phrases.filter(p => {
    if (state.selectedScene !== 'all' && p.scene !== state.selectedScene) return false;
    if (state.hideMastered && state.mastered.has(p.id)) return false;
    if (q) {
      const hay = `${p.text} ${p.reading || ''} ${p.ja} ${p.textbook} ${p.nuance} ${(p.alt || []).join(' ')}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

function shuffleArray(arr) {
  const a = [...arr];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

function toggleMastered(phraseId) {
  if (state.mastered.has(phraseId)) {
    state.mastered.delete(phraseId);
  } else {
    state.mastered.add(phraseId);
  }
  saveStorage();
  updateGlobalProgress();
}

function recordScore(phraseId, score) {
  const prev = state.bestScores[phraseId] || 0;
  if (score > prev) {
    state.bestScores[phraseId] = score;
  }
  if (score >= 85 && !state.mastered.has(phraseId)) {
    state.mastered.add(phraseId);
    showToast('🎉 高スコア達成！自動で習得済みにしました');
  }
  saveStorage();
  updateGlobalProgress();
}

function updateGlobalProgress() {
  const mc = document.getElementById('masteredCount');
  const tc = document.getElementById('totalCount');
  if (mc) mc.textContent = String(state.mastered.size);
  if (tc) tc.textContent = String(state.phrases.length);
}

function casualLabel(level) {
  if (level === 3) return { text: '超カジュアル', cls: 'badge-casual-3' };
  if (level === 2) return { text: '日常カジュアル', cls: 'badge-casual-2' };
  return { text: '丁寧カジュアル', cls: 'badge-casual-1' };
}

function escapeHtml(str) {
  return String(str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

// -------------------- Render: Phrases Mode --------------------
function renderSceneShelf() {
  const shelf = document.getElementById('sceneShelf');
  if (!shelf) return;
  const allMastered = state.mastered.size;

  const cards = [
    {
      id: 'all',
      icon: '🌈',
      title: 'すべて表示',
      count: `${allMastered} / ${state.phrases.length} 習得`
    },
    ...state.scenes.map(sc => {
      const items = state.phrases.filter(p => p.scene === sc.id);
      const m = items.filter(p => state.mastered.has(p.id)).length;
      return {
        id: sc.id,
        icon: sc.icon,
        title: sc.title,
        count: `${m} / ${items.length} 習得`
      };
    })
  ];

  shelf.innerHTML = cards.map(c => `
    <button type="button" class="scene-card ${state.selectedScene === c.id ? 'active' : ''}" data-scene="${c.id}">
      <div class="scene-card-icon">${c.icon}</div>
      <div class="scene-card-title">${escapeHtml(c.title)}</div>
      <div class="scene-card-count">${escapeHtml(c.count)}</div>
    </button>
  `).join('');

  shelf.querySelectorAll('.scene-card').forEach(btn => {
    btn.addEventListener('click', () => {
      state.selectedScene = btn.dataset.scene;
      renderPhrasesMode();
    });
  });

  // Banner
  const banner = document.getElementById('selectedSceneBanner');
  if (banner) {
    if (state.selectedScene === 'all') {
      banner.innerHTML = `
        <div>
          <h2 class="scene-banner-title">🌈 全シーンのカジュアル表現（${state.phrases.length}フレーズ）</h2>
          <p class="scene-banner-desc">日常雑談・カフェ・旅行・友達づくりやSNS交流まで、すぐ口から出したい表現を厳選。</p>
        </div>
      `;
    } else {
      const sc = state.sceneMap[state.selectedScene];
      banner.innerHTML = `
        <div>
          <h2 class="scene-banner-title">${sc.icon} ${escapeHtml(sc.title)}</h2>
          <p class="scene-banner-desc">${escapeHtml(sc.desc)}</p>
        </div>
      `;
    }
  }
}

function renderBasicsDrawer() {
  const drawer = document.getElementById('basicsDrawer');
  if (!drawer) return;
  const basics = state.basics || [];
  if (!basics.length) {
    drawer.classList.add('hidden');
    drawer.innerHTML = '';
    return;
  }
  drawer.classList.remove('hidden');
  const langName = (state.currentLang && state.currentLang.shortName) || 'この言語';
  const preview = basics.slice(0, 2).map(b => b.text).join(' / ');
  const isOpen = !!state.basicsOpen;

  drawer.innerHTML = `
    <button type="button" class="basics-toggle" id="basicsToggleBtn" aria-expanded="${isOpen}">
      <div class="basics-toggle-left">
        <span class="basics-pill">🔰 まずはこれだけ</span>
        <div class="basics-toggle-text">
          <strong>${escapeHtml(langName)}の超基本 10選（固定順）</strong>
          <span class="basics-toggle-sub">${escapeHtml(preview)} など最初に覚えたい定番ワード</span>
        </div>
      </div>
      <span class="basics-chevron ${isOpen ? 'open' : ''}">${isOpen ? '閉じる ▴' : '開く ▾'}</span>
    </button>
    ${isOpen ? `
      <div class="basics-body">
        <div class="basics-toolbar">
          <span class="basics-note">※ メインのランダムフレーズ帳（${state.phrases.length}選）とは別枠で、いつでも固定順で確認できます。</span>
          <div class="basics-toolbar-actions">
            <button type="button" class="btn-secondary btn-sm" id="playAllBasicsBtn">▶ 10選を連続再生</button>
            <button type="button" class="btn-ghost btn-sm" id="stopBasicsBtn">■ 停止</button>
          </div>
        </div>
        <div class="basics-grid">
          ${basics.map((b, idx) => `
            <article class="basic-card ${state.activePhraseId === b.id ? 'playing' : ''}" data-id="${b.id}">
              <div class="basic-card-head">
                <span class="basic-num">${String(idx + 1).padStart(2, '0')}</span>
                <div class="basic-main">
                  <div class="basic-text">${escapeHtml(b.text)}</div>
                  ${b.reading ? `<div class="basic-reading">${escapeHtml(b.reading)}</div>` : ''}
                  <div class="basic-ja">${escapeHtml(b.ja)}</div>
                </div>
              </div>
              <div class="basic-meta">
                <div class="basic-tip"><span class="tip-tag">発音</span> ${escapeHtml(b.pronunciationTip)}</div>
                <div class="basic-nuance">${escapeHtml(b.nuance)}</div>
                ${b.alt && b.alt.length ? `<div class="basic-alt">言い換え: ${escapeHtml(b.alt.join(' / '))}</div>` : ''}
              </div>
              <div class="basic-actions">
                <button type="button" class="btn-secondary btn-sm js-basic-speak" data-id="${b.id}">🔊 再生</button>
                <button type="button" class="btn-ghost btn-sm js-basic-slow" data-id="${b.id}">🐢 ゆっくり</button>
              </div>
            </article>
          `).join('')}
        </div>
      </div>
    ` : ''}
  `;

  drawer.querySelector('#basicsToggleBtn')?.addEventListener('click', () => {
    state.basicsOpen = !state.basicsOpen;
    renderBasicsDrawer();
  });

  if (isOpen) {
    drawer.querySelector('#playAllBasicsBtn')?.addEventListener('click', playAllBasics);
    drawer.querySelector('#stopBasicsBtn')?.addEventListener('click', stopAudio);
    drawer.querySelectorAll('.js-basic-speak').forEach(btn => {
      btn.addEventListener('click', () => {
        const b = state.basics.find(x => x.id === btn.dataset.id);
        if (!b) return;
        stopAudio();
        state.activePhraseId = b.id;
        updatePlayingHighlight();
        speakText(b.text, state.speechRate, () => {
          state.activePhraseId = null;
          updatePlayingHighlight();
        });
      });
    });
    drawer.querySelectorAll('.js-basic-slow').forEach(btn => {
      btn.addEventListener('click', () => {
        const b = state.basics.find(x => x.id === btn.dataset.id);
        if (!b) return;
        stopAudio();
        state.activePhraseId = b.id;
        updatePlayingHighlight();
        speakText(b.text, 0.72, () => {
          state.activePhraseId = null;
          updatePlayingHighlight();
        });
      });
    });
  }
}

function renderPhrasesMode() {
  renderBasicsDrawer();
  renderSceneShelf();
  const list = getFilteredPhrases();
  const meta = document.getElementById('phraseListMeta');
  if (meta) meta.textContent = `${list.length} 件を表示中`;

  const container = document.getElementById('phraseList');
  if (!container) return;

  if (!list.length) {
    container.innerHTML = `<div class="stage-card" style="text-align:center;color:var(--text-muted);">条件に一致するフレーズがありません。</div>`;
    return;
  }

  container.innerHTML = list.map(p => {
    const sc = state.sceneMap[p.scene];
    const isMastered = state.mastered.has(p.id);
    const best = state.bestScores[p.id];
    const cas = casualLabel(p.casual);
    return `
      <article class="phrase-card ${isMastered ? 'mastered' : ''} ${state.activePhraseId === p.id ? 'playing' : ''}" data-id="${p.id}">
        <div class="phrase-top">
          <div class="phrase-badges">
            <span class="badge">${sc ? `${sc.icon} ${escapeHtml(sc.title)}` : ''}</span>
            <span class="badge ${cas.cls}">${cas.text}</span>
            ${best ? `<span class="badge badge-score">🎤 ベスト ${best}%</span>` : ''}
          </div>
        </div>
        <div class="phrase-en">${escapeHtml(p.text)}</div>${p.reading ? `<div class="phrase-reading">${escapeHtml(p.reading)}</div>` : ""}
        <p class="phrase-ja">${escapeHtml(p.ja)}</p>

        <div class="phrase-tip-box">
          <div class="tip-line">
            <span class="tip-tag">発音コツ</span>
            <span>${escapeHtml(p.pronunciationTip)}</span>
          </div>
          <div class="tip-line">
            <span class="tip-tag muted">${escapeHtml((state.currentLang && state.currentLang.textbookLabel) || '教科書表現')}</span>
            <span style="color:var(--text-muted);">${escapeHtml(p.textbook)}</span>
          </div>
          <div class="tip-line">
            <span class="tip-tag muted">ニュアンス</span>
            <span>${escapeHtml(p.nuance)}</span>
          </div>
          ${p.alt && p.alt.length ? `
          <div class="tip-line">
            <span class="tip-tag muted">言い換え</span>
            <span style="color:var(--text);">${escapeHtml(p.alt.join(' / '))}</span>
          </div>` : ''}
        </div>

        <div class="phrase-actions">
          <button type="button" class="btn-secondary js-speak" data-id="${p.id}">🔊 再生</button>
          <button type="button" class="btn-ghost js-slow" data-id="${p.id}">🐢 ゆっくり</button>
          <button type="button" class="btn-ghost js-jump-pronounce" data-id="${p.id}">🎤 発音テスト</button>
          <button type="button" class="master-btn ${isMastered ? 'is-mastered' : ''} js-master" data-id="${p.id}">
            ${isMastered ? '✅ 習得済み' : '○ 未習得'}
          </button>
        </div>
      </article>
    `;
  }).join('');

  container.querySelectorAll('.js-speak').forEach(btn => {
    btn.addEventListener('click', () => {
      const p = state.phrases.find(x => x.id === btn.dataset.id);
      if (p) {
        stopAudio();
        state.activePhraseId = p.id;
        updatePlayingHighlight();
        speakText(p.text, state.speechRate, () => {
          state.activePhraseId = null;
          updatePlayingHighlight();
        });
      }
    });
  });

  container.querySelectorAll('.js-slow').forEach(btn => {
    btn.addEventListener('click', () => {
      const p = state.phrases.find(x => x.id === btn.dataset.id);
      if (p) {
        stopAudio();
        speakText(p.text, 0.72);
      }
    });
  });

  container.querySelectorAll('.js-jump-pronounce').forEach(btn => {
    btn.addEventListener('click', () => {
      jumpToPronouncePhrase(btn.dataset.id);
    });
  });

  container.querySelectorAll('.js-master').forEach(btn => {
    btn.addEventListener('click', () => {
      toggleMastered(btn.dataset.id);
      renderPhrasesMode();
    });
  });
}

// -------------------- Render: Quick Response (瞬発力トレ) --------------------
function stopQuickTimer() {
  if (state.quickTimerHandle) {
    clearInterval(state.quickTimerHandle);
    state.quickTimerHandle = null;
  }
}

function buildQuickQueue(onlyWrong = false) {
  stopQuickTimer();
  stopListening();
  let pool = state.phrases.filter(p => {
    if (onlyWrong) return state.quickWrongIds.has(p.id);
    if (state.quickScene !== 'all' && p.scene !== state.quickScene) return false;
    if (state.quickUnmasteredOnly && state.mastered.has(p.id)) return false;
    return true;
  });
  if (!pool.length) pool = [...state.phrases];
  state.quickQueue = shuffleArray(pool);
  state.quickIndex = 0;
  state.quickRevealed = false;
  state.quickEval = null;
  if (!onlyWrong) {
    state.quickCleared = 0;
    state.quickWrongIds.clear();
  }
  startQuickQuestionTimer();
  renderQuickMode();
}

function startQuickQuestionTimer() {
  stopQuickTimer();
  if (state.quickTimerSec <= 0 || state.quickRevealed) return;
  state.quickTimeLeftMs = state.quickTimerSec * 1000;
  const totalMs = state.quickTimeLeftMs;

  state.quickTimerHandle = setInterval(() => {
    state.quickTimeLeftMs -= 100;
    const fill = document.getElementById('quickTimerFill');
    const txt = document.getElementById('quickTimerText');
    if (fill) {
      const pct = Math.max(0, (state.quickTimeLeftMs / totalMs) * 100);
      fill.style.width = `${pct}%`;
      fill.classList.toggle('urgent', pct < 35);
    }
    if (txt) {
      txt.textContent = `残り ${(Math.max(0, state.quickTimeLeftMs) / 1000).toFixed(1)} 秒`;
    }
    if (state.quickTimeLeftMs <= 0) {
      stopQuickTimer();
      if (!state.quickRevealed && !state.isListening) {
        state.quickRevealed = true;
        const current = state.quickQueue[state.quickIndex];
        if (current) {
          state.quickWrongIds.add(current.id);
          speakText(current.text, state.speechRate);
        }
        renderQuickMode();
      }
    }
  }, 100);
}

function renderEvalHtml(ev) {
  if (!ev) return '';
  return `
    <div class="eval-box">
      <div class="eval-header">
        <span class="eval-verdict ${ev.level}">${ev.verdict}</span>
        <span class="eval-score-pill">${ev.score}%</span>
      </div>
      <div class="word-chips">
        ${ev.wordResults.map(w => `<span class="word-chip ${w.status}">${escapeHtml(w.word)}</span>`).join('')}
      </div>
      <p class="heard-line">聞き取った英語: "${escapeHtml(ev.spoken)}"</p>
    </div>
  `;
}

function renderQuickMode() {
  const stage = document.getElementById('quickStage');
  const meta = document.getElementById('quickStatsMeta');
  if (meta) meta.textContent = `クリア ${state.quickCleared}問 / 要復習 ${state.quickWrongIds.size}問`;
  if (!stage) return;

  if (!state.quickQueue.length) {
    stage.innerHTML = `<p style="text-align:center;">問題がありません。</p>`;
    return;
  }

  const item = state.quickQueue[state.quickIndex];
  const sc = state.sceneMap[item.scene];
  const isSilent = state.quickInputMode === 'silent' || !SpeechRec;

  stage.innerHTML = `
    <div class="stage-top">
      <span class="badge">${sc ? `${sc.icon} ${escapeHtml(sc.title)}` : ''}</span>
      <span class="stage-counter">${state.quickIndex + 1} / ${state.quickQueue.length}</span>
    </div>

    ${state.quickTimerSec > 0 && !state.quickRevealed ? `
      <div class="timer-wrap">
        <div class="timer-head">
          <span>パッと口から出してみよう！</span>
          <span id="quickTimerText">残り ${(Math.max(0, state.quickTimeLeftMs) / 1000).toFixed(1)} 秒</span>
        </div>
        <div class="timer-bar-bg">
          <div id="quickTimerFill" class="timer-bar-fill" style="width:${Math.max(0, (state.quickTimeLeftMs / (state.quickTimerSec * 1000)) * 100)}%"></div>
        </div>
      </div>
    ` : ''}

    <div class="prompt-box">
      <div class="prompt-label">この場面、英語でパッと言うと？</div>
      <h2 class="prompt-main">${escapeHtml(item.ja)}</h2>
      <p class="prompt-sub">${escapeHtml(item.nuance)}</p>
    </div>

    ${!isSilent ? `
      <div class="mic-zone">
        <button id="quickMicBtn" type="button" class="mic-btn ${state.isListening && state.listeningContext === 'quick' ? 'listening' : ''}">
          ${state.isListening && state.listeningContext === 'quick' ? '⏹ 聞き取り中…（タップで停止）' : '🎤 声でパッと答える'}
        </button>
        <div id="quickLiveTranscript" class="live-transcript"></div>
      </div>
    ` : ''}

    ${!state.quickRevealed ? `
      <div style="display:flex;justify-content:center;gap:10px;margin-top:8px;">
        <button id="quickRevealBtn" type="button" class="btn-secondary">👀 答えを見る（お手本再生）</button>
      </div>
    ` : `
      <div class="eval-box" style="border-color:rgba(52,211,153,0.35);">
        <div class="prompt-label">ネイティブの定番フレーズ</div>
        <div class="phrase-en" style="margin-bottom:6px;">${escapeHtml(item.text)}</div>
        <div class="tip-line" style="margin-bottom:6px;">
          <span class="tip-tag">発音コツ</span>
          <span>${escapeHtml(item.pronunciationTip)}</span>
        </div>
        ${item.alt && item.alt.length ? `
          <div class="tip-line" style="margin-bottom:10px;">
            <span class="tip-tag muted">別表現</span>
            <span style="color:var(--text);">${escapeHtml(item.alt.join(' / '))}</span>
          </div>` : ''}
        <div class="phrase-actions">
          <button id="quickSpeakBtn" type="button" class="btn-secondary">🔊 お手本を聞く</button>
          <button id="quickSlowBtn" type="button" class="btn-ghost">🐢 ゆっくり</button>
          ${isSilent ? `
            <button id="quickMarkOkBtn" type="button" class="btn-primary" style="margin-left:auto;">✅ 言えた！次へ</button>
            <button id="quickMarkNgBtn" type="button" class="btn-ghost">💦 詰まった</button>
          ` : ''}
        </div>
      </div>
    `}

    ${renderEvalHtml(state.quickEval)}

    <div class="stage-nav">
      <button id="quickPrevBtn" type="button" class="btn-ghost">← 前へ</button>
      ${state.quickWrongIds.size > 0 ? `<button id="quickReviewWrongBtn" type="button" class="btn-ghost">🔁 苦手だけ復習 (${state.quickWrongIds.size})</button>` : ''}
      <button id="quickNextBtn" type="button" class="btn-primary">次の問題 →</button>
    </div>
  `;

  const micBtn = document.getElementById('quickMicBtn');
  if (micBtn) {
    micBtn.addEventListener('click', () => {
      stopQuickTimer();
      startListening(
        'quick',
        text => {
          const live = document.getElementById('quickLiveTranscript');
          if (live) live.textContent = text ? `「${text}」` : '';
        },
        finalText => {
          const ev = evaluateSpeech(item.text, finalText, item.alt || []);
          state.quickEval = ev;
          state.quickRevealed = true;
          recordScore(item.id, ev.score);
          if (ev.score >= 70) {
            state.quickCleared++;
            state.quickWrongIds.delete(item.id);
          } else {
            state.quickWrongIds.add(item.id);
          }
          renderQuickMode();
        }
      );
      renderQuickMode();
    });
  }

  const revealBtn = document.getElementById('quickRevealBtn');
  if (revealBtn) {
    revealBtn.addEventListener('click', () => {
      stopQuickTimer();
      state.quickRevealed = true;
      speakText(item.text, state.speechRate);
      renderQuickMode();
    });
  }

  const speakBtn = document.getElementById('quickSpeakBtn');
  if (speakBtn) speakBtn.addEventListener('click', () => speakText(item.text, state.speechRate));

  const slowBtn = document.getElementById('quickSlowBtn');
  if (slowBtn) slowBtn.addEventListener('click', () => speakText(item.text, 0.72));

  const okBtn = document.getElementById('quickMarkOkBtn');
  if (okBtn) {
    okBtn.addEventListener('click', () => {
      state.quickCleared++;
      state.quickWrongIds.delete(item.id);
      if (!state.mastered.has(item.id)) toggleMastered(item.id);
      moveQuick(1);
    });
  }

  const ngBtn = document.getElementById('quickMarkNgBtn');
  if (ngBtn) {
    ngBtn.addEventListener('click', () => {
      state.quickWrongIds.add(item.id);
      showToast('復習リストに追加しました');
      moveQuick(1);
    });
  }

  document.getElementById('quickPrevBtn')?.addEventListener('click', () => moveQuick(-1));
  document.getElementById('quickNextBtn')?.addEventListener('click', () => moveQuick(1));
  document.getElementById('quickReviewWrongBtn')?.addEventListener('click', () => buildQuickQueue(true));
}

function moveQuick(delta) {
  stopQuickTimer();
  stopListening();
  stopAudio();
  const len = state.quickQueue.length;
  if (!len) return;
  state.quickIndex = (state.quickIndex + delta + len) % len;
  state.quickRevealed = false;
  state.quickEval = null;
  startQuickQuestionTimer();
  renderQuickMode();
}

// -------------------- Render: Pronunciation Dojo (発音チェック) --------------------
function buildPronounceQueue(shuffle = false) {
  stopListening();
  let pool = state.phrases.filter(p => {
    if (state.pronounceScene !== 'all' && p.scene !== state.pronounceScene) return false;
    if (state.pronounceUnmasteredOnly && state.mastered.has(p.id)) return false;
    return true;
  });
  if (!pool.length) pool = [...state.phrases];
  state.pronounceQueue = shuffle ? shuffleArray(pool) : pool;
  state.pronounceIndex = 0;
  state.pronounceEval = null;
  renderPronounceMode();
}

function jumpToPronouncePhrase(phraseId) {
  state.pronounceScene = 'all';
  state.pronounceUnmasteredOnly = false;
  const sel = document.getElementById('pronounceSceneSelect');
  if (sel) sel.value = 'all';
  const chk = document.getElementById('pronounceUnmasteredOnly');
  if (chk) chk.checked = false;

  state.pronounceQueue = [...state.phrases];
  const idx = state.pronounceQueue.findIndex(p => p.id === phraseId);
  state.pronounceIndex = idx >= 0 ? idx : 0;
  state.pronounceEval = null;
  switchMode('pronounce');
}

function renderPronounceMode() {
  const stage = document.getElementById('pronounceStage');
  const meta = document.getElementById('pronounceStatsMeta');
  const scoredCount = Object.keys(state.bestScores).length;
  if (meta) meta.textContent = `発音テスト済み ${scoredCount} / ${state.phrases.length}`;
  if (!stage) return;

  if (!state.pronounceQueue.length) {
    stage.innerHTML = `<p style="text-align:center;">フレーズがありません。</p>`;
    return;
  }

  const item = state.pronounceQueue[state.pronounceIndex];
  const sc = state.sceneMap[item.scene];
  const best = state.bestScores[item.id];
  const isMastered = state.mastered.has(item.id);

  stage.innerHTML = `
    <div class="stage-top">
      <div class="phrase-badges">
        <span class="badge">${sc ? `${sc.icon} ${escapeHtml(sc.title)}` : ''}</span>
        ${best ? `<span class="badge badge-score">ベスト ${best}%</span>` : ''}
      </div>
      <span class="stage-counter">${state.pronounceIndex + 1} / ${state.pronounceQueue.length}</span>
    </div>

    <div class="prompt-box">
      <div class="prompt-label">お手本を聞いて、そのまま声に出してみよう</div>
      <h2 class="prompt-main">${escapeHtml(item.text)}</h2>
      <p class="prompt-sub">${escapeHtml(item.ja)}</p>
    </div>

    <div class="phrase-tip-box">
      <div class="tip-line">
        <span class="tip-tag">ネイティブ発音コツ</span>
        <span>${escapeHtml(item.pronunciationTip)}</span>
      </div>
      <div class="tip-line">
        <span class="tip-tag muted">ニュアンス</span>
        <span>${escapeHtml(item.nuance)}</span>
      </div>
    </div>

    <div style="display:flex;flex-wrap:wrap;justify-content:center;gap:8px;margin-bottom:6px;">
      <button id="proSlowBtn" type="button" class="btn-ghost">🐢 ゆっくり (0.72x)</button>
      <button id="proNormalBtn" type="button" class="btn-secondary">🔊 お手本 (0.95x)</button>
      <button id="proFastBtn" type="button" class="btn-ghost">⚡ ネイティブ速め (1.15x)</button>
    </div>

    <div class="mic-zone">
      <button id="proMicBtn" type="button" class="mic-btn ${state.isListening && state.listeningContext === 'pronounce' ? 'listening' : ''}">
        ${state.isListening && state.listeningContext === 'pronounce' ? '⏹ 聞き取り中…（タップで停止）' : '🎤 マイクを押して発音チェック'}
      </button>
      <div id="proLiveTranscript" class="live-transcript"></div>
    </div>

    ${renderEvalHtml(state.pronounceEval)}

    <div class="stage-nav">
      <button id="proPrevBtn" type="button" class="btn-ghost">← 前のフレーズ</button>
      <button id="proMasterBtn" type="button" class="master-btn ${isMastered ? 'is-mastered' : ''}" style="margin-left:0;">
        ${isMastered ? '✅ 習得済み' : '○ 習得済みにする'}
      </button>
      <button id="proNextBtn" type="button" class="btn-primary">次のフレーズ →</button>
    </div>
  `;

  document.getElementById('proSlowBtn')?.addEventListener('click', () => speakText(item.text, 0.72));
  document.getElementById('proNormalBtn')?.addEventListener('click', () => speakText(item.text, 0.95));
  document.getElementById('proFastBtn')?.addEventListener('click', () => speakText(item.text, 1.15));

  document.getElementById('proMicBtn')?.addEventListener('click', () => {
    startListening(
      'pronounce',
      text => {
        const live = document.getElementById('proLiveTranscript');
        if (live) live.textContent = text ? `「${text}」` : '';
      },
      finalText => {
        const ev = evaluateSpeech(item.text, finalText);
        state.pronounceEval = ev;
        recordScore(item.id, ev.score);
        renderPronounceMode();
      }
    );
    renderPronounceMode();
  });

  document.getElementById('proMasterBtn')?.addEventListener('click', () => {
    toggleMastered(item.id);
    renderPronounceMode();
  });

  document.getElementById('proPrevBtn')?.addEventListener('click', () => {
    stopListening();
    const len = state.pronounceQueue.length;
    state.pronounceIndex = (state.pronounceIndex - 1 + len) % len;
    state.pronounceEval = null;
    renderPronounceMode();
  });

  document.getElementById('proNextBtn')?.addEventListener('click', () => {
    stopListening();
    const len = state.pronounceQueue.length;
    state.pronounceIndex = (state.pronounceIndex + 1) % len;
    state.pronounceEval = null;
    renderPronounceMode();
  });
}

// -------------------- Render: Mini Dialogue (3往復ミニ会話) --------------------
function startDialogue(dialogueId, autoSpeakFirst = true) {
  stopListening();
  stopAudio();
  const dlg = state.dialogues.find(d => d.id === dialogueId) || state.dialogues[0];
  if (!dlg) return;
  state.selectedDialogueId = dlg.id;
  state.dialogueTurnIndex = 0;
  state.dialogueFinished = false;
  state.dialogueEval = null;
  state.dialogueHistory = [
    {
      role: 'partner',
      name: dlg.partnerName,
      en: dlg.turns[0].partnerText,
      ja: dlg.turns[0].partnerJa
    }
  ];
  renderDialogueMode();
  if (autoSpeakFirst) {
    speakText(dlg.turns[0].partnerText, state.speechRate);
  }
}

function advanceDialogue(spokenText, score = 100) {
  const dlg = state.dialogues.find(d => d.id === state.selectedDialogueId);
  if (!dlg) return;
  const turn = dlg.turns[state.dialogueTurnIndex];

  state.dialogueHistory.push({
    role: 'user',
    name: 'You',
    en: spokenText || turn.userText,
    ja: turn.userJa,
    score
  });

  const nextIdx = state.dialogueTurnIndex + 1;
  state.dialogueEval = null;

  if (nextIdx < dlg.turns.length) {
    state.dialogueTurnIndex = nextIdx;
    const nextTurn = dlg.turns[nextIdx];
    state.dialogueHistory.push({
      role: 'partner',
      name: dlg.partnerName,
      en: nextTurn.partnerText,
      ja: nextTurn.partnerJa
    });
    renderDialogueMode();
    speakText(nextTurn.partnerText, state.speechRate);
  } else {
    state.dialogueFinished = true;
    state.dialogueHistory.push({
      role: 'partner',
      name: dlg.partnerName,
      en: dlg.closingText,
      ja: dlg.closingJa
    });
    state.completedDialogues.add(dlg.id);
    saveStorage();
    renderDialogueMode();
    speakText(dlg.closingText, state.speechRate);
  }
}

function renderDialogueShelf() {
  const shelf = document.getElementById('dialogueShelf');
  const meta = document.getElementById('dialogueStatsMeta');
  if (meta) meta.textContent = `クリア ${state.completedDialogues.size} / ${state.dialogues.length} シーン`;
  if (!shelf) return;

  shelf.innerHTML = state.dialogues.map(d => {
    const done = state.completedDialogues.has(d.id);
    return `
      <button type="button" class="dialogue-pick ${d.id === state.selectedDialogueId ? 'active' : ''}" data-id="${d.id}">
        <div class="dialogue-pick-head">
          <span>${d.icon}</span>
          <span class="badge ${done ? 'badge-casual-2' : ''}">${done ? '✅ クリア' : d.level}</span>
        </div>
        <div class="dialogue-pick-title">${escapeHtml(d.title)}</div>
      </button>
    `;
  }).join('');

  shelf.querySelectorAll('.dialogue-pick').forEach(btn => {
    btn.addEventListener('click', () => startDialogue(btn.dataset.id, true));
  });
}

function renderDialogueMode() {
  renderDialogueShelf();
  const stage = document.getElementById('dialogueStage');
  if (!stage) return;

  const dlg = state.dialogues.find(d => d.id === state.selectedDialogueId);
  if (!dlg) return;

  const currentTurn = dlg.turns[state.dialogueTurnIndex];
  const isSilent = state.dialogueInputMode === 'silent' || !SpeechRec;

  let hintHtml = '';
  if (!state.dialogueFinished && currentTurn) {
    if (state.dialogueHint === 'full') {
      hintHtml = `
        <div class="turn-hint">
          <div style="font-weight:800;color:var(--accent);margin-bottom:3px;">${escapeHtml(currentTurn.userText)}</div>
          <div style="font-size:0.78rem;color:var(--text-muted);">発音コツ: ${escapeHtml(currentTurn.tip)}</div>
        </div>
      `;
    } else if (state.dialogueHint === 'initials') {
      hintHtml = `
        <div class="turn-hint">
          <div style="font-weight:700;color:#8a5612;letter-spacing:0.03em;">${escapeHtml(makeInitialsHint(currentTurn.userText))}</div>
        </div>
      `;
    }
  }

  stage.innerHTML = `
    <div class="dialogue-setting">
      <strong>${dlg.icon} ${escapeHtml(dlg.title)}</strong><br />
      <span>${escapeHtml(dlg.setting)}</span>
    </div>

    <div class="chat-log">
      ${state.dialogueHistory.map((m, idx) => `
        <div class="chat-row ${m.role}">
          <span class="chat-sender">${escapeHtml(m.name)}${m.score ? ` · 🎤 ${m.score}%` : ''}</span>
          <div class="chat-bubble">
            <div class="chat-en">${escapeHtml(m.en)}</div>
            <div class="chat-ja">${escapeHtml(m.ja)}</div>
            <button type="button" class="chat-audio-btn js-chat-speak" data-idx="${idx}">🔊 聞く</button>
          </div>
        </div>
      `).join('')}
    </div>

    ${!state.dialogueFinished && currentTurn ? `
      <div class="user-turn-panel">
        <div class="turn-mission">あなたの番（ターン ${state.dialogueTurnIndex + 1} / ${dlg.turns.length}）</div>
        <div class="turn-ja">「${escapeHtml(currentTurn.userJa)}」</div>
        ${hintHtml}

        ${!isSilent ? `
          <div class="mic-zone" style="margin:10px 0 6px;">
            <button id="dlgMicBtn" type="button" class="mic-btn ${state.isListening && state.listeningContext === 'dialogue' ? 'listening' : ''}">
              ${state.isListening && state.listeningContext === 'dialogue' ? '⏹ 聞き取り中…（タップで停止）' : '🎤 声で返事する'}
            </button>
            <div id="dlgLiveTranscript" class="live-transcript"></div>
          </div>
          <div style="display:flex;flex-wrap:wrap;justify-content:center;gap:8px;margin-top:6px;">
            <button id="dlgModelSpeakBtn" type="button" class="btn-ghost">🔊 お手本を聞く</button>
            <button id="dlgSkipBtn" type="button" class="btn-ghost">次へ進む →</button>
          </div>
        ` : `
          <div style="display:flex;flex-wrap:wrap;gap:8px;">
            <button id="dlgModelSpeakBtn" type="button" class="btn-secondary">🔊 お手本を聞く</button>
            <button id="dlgSkipBtn" type="button" class="btn-primary" style="margin-left:auto;">✅ 言えた！返事する →</button>
          </div>
        `}

        ${renderEvalHtml(state.dialogueEval)}
      </div>
    ` : `
      <div class="dialogue-complete">
        <h3 style="margin:0 0 6px;">🎉 ミニ会話クリア！</h3>
        <p style="margin:0 0 14px;font-size:0.86rem;color:var(--text-muted);">いいキャッチボールでした！次は「頭文字ヒント」や「ヒントなし」にも挑戦してみよう。</p>
        <div style="display:flex;flex-wrap:wrap;justify-content:center;gap:10px;">
          <button id="dlgReplayBtn" type="button" class="btn-secondary">↻ もう一回やる</button>
          <button id="dlgNextSceneBtn" type="button" class="btn-primary">次のシーンへ →</button>
        </div>
      </div>
    `}
  `;

  stage.querySelectorAll('.js-chat-speak').forEach(btn => {
    btn.addEventListener('click', () => {
      const m = state.dialogueHistory[Number(btn.dataset.idx)];
      if (m) speakText(m.en, state.speechRate);
    });
  });

  document.getElementById('dlgModelSpeakBtn')?.addEventListener('click', () => {
    if (currentTurn) speakText(currentTurn.userText, state.speechRate);
  });

  document.getElementById('dlgSkipBtn')?.addEventListener('click', () => {
    if (currentTurn) advanceDialogue(currentTurn.userText, null);
  });

  document.getElementById('dlgMicBtn')?.addEventListener('click', () => {
    if (!currentTurn) return;
    startListening(
      'dialogue',
      text => {
        const live = document.getElementById('dlgLiveTranscript');
        if (live) live.textContent = text ? `「${text}」` : '';
      },
      finalText => {
        const ev = evaluateSpeech(currentTurn.userText, finalText, currentTurn.accept || []);
        if (ev.score >= 65) {
          showToast(`✨ 通じた！（${ev.score}%）`);
          advanceDialogue(finalText, ev.score);
        } else {
          state.dialogueEval = ev;
          renderDialogueMode();
        }
      }
    );
    renderDialogueMode();
  });

  document.getElementById('dlgReplayBtn')?.addEventListener('click', () => startDialogue(dlg.id, true));
  document.getElementById('dlgNextSceneBtn')?.addEventListener('click', () => {
    const idx = state.dialogues.findIndex(d => d.id === dlg.id);
    const next = state.dialogues[(idx + 1) % state.dialogues.length];
    if (next) startDialogue(next.id, true);
  });
}

// -------------------- Mode Switching --------------------
function switchMode(newMode) {
  stopQuickTimer();
  stopListening();
  stopAudio();
  state.mode = newMode;

  const tabs = {
    phrases: 'tabPhrases',
    quick: 'tabQuick',
    pronounce: 'tabPronounce',
    dialogue: 'tabDialogue'
  };
  const sections = {
    phrases: 'phrasesSection',
    quick: 'quickSection',
    pronounce: 'pronounceSection',
    dialogue: 'dialogueSection'
  };

  Object.entries(tabs).forEach(([k, id]) => {
    const btn = document.getElementById(id);
    if (btn) {
      btn.classList.toggle('active', k === newMode);
      btn.setAttribute('aria-selected', String(k === newMode));
    }
  });
  Object.entries(sections).forEach(([k, id]) => {
    document.getElementById(id)?.classList.toggle('hidden', k !== newMode);
  });

  if (newMode === 'quick' && !state.quickQueue.length) {
    buildQuickQueue(false);
    return;
  }
  if (newMode === 'pronounce' && !state.pronounceQueue.length) {
    buildPronounceQueue(false);
    return;
  }
  if (newMode === 'dialogue' && !state.dialogueHistory.length) {
    startDialogue(state.selectedDialogueId, false);
    return;
  }

  renderCurrentMode();
}

function renderCurrentMode() {
  if (state.mode === 'phrases') renderPhrasesMode();
  else if (state.mode === 'quick') renderQuickMode();
  else if (state.mode === 'pronounce') renderPronounceMode();
  else if (state.mode === 'dialogue') renderDialogueMode();
}

// -------------------- Init & Event Binding --------------------
function populateSceneSelects() {
  const selects = [
    { el: document.getElementById('quickSceneSelect'), label: '全シーン（ランダム）' },
    { el: document.getElementById('pronounceSceneSelect'), label: '全シーン' }
  ];
  selects.forEach(({ el, label }) => {
    if (!el) return;
    el.innerHTML = `<option value="all">${label}</option>`;
    state.scenes.forEach(s => {
      const opt = document.createElement('option');
      opt.value = s.id;
      opt.textContent = `${s.icon} ${s.title}`;
      el.appendChild(opt);
    });
  });
}

function bindEvents() {
  document.getElementById('tabPhrases')?.addEventListener('click', () => switchMode('phrases'));
  document.getElementById('tabQuick')?.addEventListener('click', () => switchMode('quick'));
  document.getElementById('tabPronounce')?.addEventListener('click', () => switchMode('pronounce'));
  document.getElementById('tabDialogue')?.addEventListener('click', () => switchMode('dialogue'));

  // Phrases controls
  document.getElementById('searchInput')?.addEventListener('input', e => {
    state.searchQuery = e.target.value;
    renderPhrasesMode();
  });
  document.getElementById('hideMasteredCheck')?.addEventListener('change', e => {
    state.hideMastered = e.target.checked;
    renderPhrasesMode();
  });
  document.getElementById('voiceSelect')?.addEventListener('change', e => {
    state.selectedVoiceName = e.target.value;
  });
  document.getElementById('rateSelect')?.addEventListener('change', e => {
    state.speechRate = Number(e.target.value) || 0.95;
  });
  document.getElementById('shufflePhrasesBtn')?.addEventListener('click', () => {
    stopAudio();
    state.phrases = shuffleArray(state.phrases);
    renderPhrasesMode();
    showToast('🔀 カードをシャッフルしました');
  });
  document.getElementById('playAllBtn')?.addEventListener('click', () => {
    if (state.isPlayingAll) {
      stopAudio();
      showToast('■ 連続聞き流しを停止しました');
    } else {
      playAllFiltered();
    }
  });
  document.getElementById('stopAudioBtn')?.addEventListener('click', () => {
    stopAudio();
    showToast('■ 音声を停止しました');
  });
  document.getElementById('floatingStopBtn')?.addEventListener('click', () => {
    stopAudio();
    showToast('■ 連続聞き流しを停止しました');
  });

  // Quick Response controls
  document.getElementById('quickSceneSelect')?.addEventListener('change', e => {
    state.quickScene = e.target.value;
    buildQuickQueue(false);
  });
  document.getElementById('quickTimerSelect')?.addEventListener('change', e => {
    state.quickTimerSec = Number(e.target.value);
    state.quickRevealed = false;
    startQuickQuestionTimer();
    renderQuickMode();
  });
  document.getElementById('quickInputSelect')?.addEventListener('change', e => {
    state.quickInputMode = e.target.value;
    renderQuickMode();
  });
  document.getElementById('quickUnmasteredOnly')?.addEventListener('change', e => {
    state.quickUnmasteredOnly = e.target.checked;
    buildQuickQueue(false);
  });
  document.getElementById('quickStartBtn')?.addEventListener('click', () => buildQuickQueue(false));

  // Pronunciation controls
  document.getElementById('pronounceSceneSelect')?.addEventListener('change', e => {
    state.pronounceScene = e.target.value;
    buildPronounceQueue(false);
  });
  document.getElementById('pronounceUnmasteredOnly')?.addEventListener('change', e => {
    state.pronounceUnmasteredOnly = e.target.checked;
    buildPronounceQueue(false);
  });
  document.getElementById('pronounceShuffleBtn')?.addEventListener('click', () => buildPronounceQueue(true));

  // Dialogue controls
  document.getElementById('dialogueHintSelect')?.addEventListener('change', e => {
    state.dialogueHint = e.target.value;
    renderDialogueMode();
  });
  document.getElementById('dialogueInputSelect')?.addEventListener('change', e => {
    state.dialogueInputMode = e.target.value;
    renderDialogueMode();
  });
  document.getElementById('dialogueResetBtn')?.addEventListener('click', () => {
    startDialogue(state.selectedDialogueId, true);
  });
}

function hexToRgba(hex, alpha) {
  const h = (hex || '#10b981').replace('#', '');
  const r = parseInt(h.slice(0, 2), 16) || 16;
  const g = parseInt(h.slice(2, 4), 16) || 185;
  const b = parseInt(h.slice(4, 6), 16) || 129;
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

const LANG_APP_NAMES = {
  'en': '英語フレーズ',
  'en-gb': 'イギリス英語フレーズ',
  'ko': '韓国語フレーズ',
  'zh-tw': '台湾華語フレーズ',
  'zh-cn': '中国語フレーズ',
  'zh-hk': '香港広東語フレーズ',
  'es-mx': 'スペイン語(MX)フレーズ',
  'es-es': 'スペイン語フレーズ',
  'fr': 'フランス語フレーズ',
  'it': 'イタリア語フレーズ',
  'de': 'ドイツ語フレーズ',
  'pt-br': 'ポルトガル語フレーズ',
  'th': 'タイ語フレーズ',
  'vi': 'ベトナム語フレーズ',
  'id': 'インドネシア語フレーズ',
  'fil': 'フィリピン語フレーズ',
  'km': 'カンボジア語フレーズ'
};

function getLangAppTitle(lang) {
  if (!lang) return '英語フレーズ';
  return LANG_APP_NAMES[lang.id] || `${lang.shortName || lang.name}フレーズ`;
}

function applyLanguageTheme(lang) {
  const root = document.documentElement;
  root.style.setProperty('--accent', lang.accent || '#10b981');
  root.style.setProperty('--accent-bright', lang.accent || '#34d399');
  root.style.setProperty('--accent-2', lang.accent2 || '#06b6d4');
  root.style.setProperty('--border-strong', hexToRgba(lang.accent, 0.42));
  root.style.setProperty('--bg-glow', hexToRgba(lang.accent, 0.22));

  const titleEl = document.getElementById('brandTitle');
  const badgeEl = document.getElementById('langBadge');
  const subEl = document.getElementById('brandSub');
  const searchEl = document.getElementById('searchInput');
  const quickLabel = document.getElementById('quickSectionLabel');
  const installModalSub = document.querySelector('.install-modal-sub');
  const appTitle = getLangAppTitle(lang);

  if (state.isAllLangMode) {
    if (titleEl) {
      titleEl.innerHTML = `<span class="brand-name">World Daily</span>`;
    }
    if (badgeEl) {
      badgeEl.textContent = `${lang.flag ? `${lang.flag} ` : ''}${lang.name || ''}`;
    }
    document.title = `World Daily — ${lang.name}`;
  } else {
    if (titleEl) {
      titleEl.innerHTML = `<span class="brand-name">${escapeHtml(appTitle)}</span>`;
    }
    if (badgeEl) {
      badgeEl.textContent = `${lang.flag ? `${lang.flag} ` : ''}${lang.nativeName || lang.name || ''}`;
    }
    document.title = `${appTitle} — ちょうどいい日常会話`;
  }
  if (installModalSub) {
    installModalSub.textContent = `${appTitle} をアプリとして快適に使えます`;
  }
  if (subEl) {
    const sMeta = getSeriesMeta(state.currentSeries || 'daily');
    subEl.textContent = (state.currentSeries && state.currentSeries !== 'daily' && sMeta && sMeta.desc)
      ? `${sMeta.icon} ${sMeta.label} — ${sMeta.desc}`
      : (lang.tagline || '');
  }
  if (searchEl) searchEl.placeholder = lang.searchPlaceholder || 'フレーズ・日本語で検索';
  if (quickLabel) quickLabel.textContent = `⚡ 瞬発力トレーニング（パッと${lang.name}を出す）`;
}

function getLangSeriesIds(lang) {
  if (lang && Array.isArray(lang.series) && lang.series.length > 0) {
    const order = Object.keys(
      (state.seriesCatalog && Object.keys(state.seriesCatalog).length > 0)
        ? state.seriesCatalog
        : DEFAULT_SERIES_CATALOG
    );
    return [...lang.series].sort((a, b) => {
      const ia = order.indexOf(a);
      const ib = order.indexOf(b);
      return (ia === -1 ? 999 : ia) - (ib === -1 ? 999 : ib);
    });
  }
  return ['daily'];
}

function getSeriesMeta(seriesId) {
  return (state.seriesCatalog && state.seriesCatalog[seriesId])
    || DEFAULT_SERIES_CATALOG[seriesId]
    || { id: seriesId, shortLabel: seriesId, label: seriesId, icon: '📚', badge: '', desc: '' };
}

function renderSeriesSwitcher() {
  const nav = document.getElementById('seriesSwitcher');
  const lang = state.currentLang;
  if (!nav || !lang) return;
  const seriesIds = getLangSeriesIds(lang);
  if (seriesIds.length <= 1) {
    nav.classList.add('hidden');
    nav.innerHTML = '';
    return;
  }
  nav.classList.remove('hidden');
  nav.innerHTML = '';
  seriesIds.forEach(sid => {
    const meta = getSeriesMeta(sid);
    const isActive = state.currentSeries === sid;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.role = 'tab';
    btn.setAttribute('aria-selected', isActive ? 'true' : 'false');
    btn.className = `series-pill${isActive ? ' active' : ''}`;
    btn.innerHTML = `<span>${escapeHtml(meta.icon || '📚')}</span><span>${escapeHtml(meta.shortLabel || meta.label)}</span>${meta.badge ? `<span class="series-pill-badge">${escapeHtml(meta.badge)}</span>` : ''}`;
    btn.addEventListener('click', () => {
      if (state.currentSeries !== sid) {
        switchSeries(sid, true);
      }
    });
    nav.appendChild(btn);
  });
}

function renderAreaSwitcher() {
  const nav = document.getElementById('areaSwitcher');
  if (!nav) return;
  nav.innerHTML = '';
  state.areas.forEach(area => {
    const langs = state.languages.filter(l => l.area === area.id);
    if (!langs.length) return;
    const isActive = state.activeAreaId === area.id;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.role = 'tab';
    btn.className = `area-tab${isActive ? ' active' : ''}`;
    btn.setAttribute('aria-selected', isActive ? 'true' : 'false');
    btn.innerHTML = `<span>${escapeHtml(area.icon || '🌐')} ${escapeHtml(area.title)}</span><span class="area-tab-count">${langs.length}</span>`;
    btn.addEventListener('click', () => {
      state.activeAreaId = area.id;
      renderAreaSwitcher();
      renderLangSwitcher();
      // If current language is not in this area, switch to the first language in this area
      if (!state.currentLang || state.currentLang.area !== area.id) {
        switchLanguage(langs[0].id, true);
      }
    });
    nav.appendChild(btn);
  });
}

function renderLangSwitcher() {
  const nav = document.getElementById('langSwitcher');
  if (!nav) return;
  nav.innerHTML = '';
  const visibleLangs = state.activeAreaId
    ? state.languages.filter(l => l.area === state.activeAreaId)
    : state.languages;
  visibleLangs.forEach(lang => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.role = 'tab';
    const isActive = state.currentLang && state.currentLang.id === lang.id;
    btn.className = `lang-pill${isActive ? ' active' : ''}`;
    btn.setAttribute('aria-selected', isActive ? 'true' : 'false');
    btn.style.setProperty('--pill-accent', lang.accent);
    btn.innerHTML = `
      <span class="lang-dot"></span>
      <span>${escapeHtml(lang.flag)} ${escapeHtml(lang.shortName || lang.name)}</span>
      <span class="lang-pill-meta">${escapeHtml(lang.statusLabel || '')}</span>
    `;
    btn.addEventListener('click', () => switchLanguage(lang.id, true));
    nav.appendChild(btn);
  });
}

function renderLangModal() {
  const body = document.getElementById('langModalBody');
  if (!body) return;
  body.innerHTML = '';

  const areas = state.areas.length ? state.areas : [{ id: 'all', title: 'すべての言語', icon: '🌐', desc: '' }];
  areas.forEach(area => {
    const langs = area.id === 'all'
      ? state.languages
      : state.languages.filter(l => l.area === area.id);
    if (!langs.length) return;

    const section = document.createElement('div');
    section.className = 'area-group';
    section.innerHTML = `
      <div class="area-group-head">
        <span class="area-group-title">${escapeHtml(area.icon || '🌐')} ${escapeHtml(area.title)}</span>
        <span class="area-group-desc">${escapeHtml(area.desc || '')}</span>
      </div>
      <div class="area-lang-grid"></div>
    `;
    const grid = section.querySelector('.area-lang-grid');
    langs.forEach(lang => {
      const card = document.createElement('button');
      card.type = 'button';
      const isActive = state.currentLang && state.currentLang.id === lang.id;
      card.className = `area-lang-card${isActive ? ' active' : ''}`;
      card.style.setProperty('--card-accent', lang.accent);
      card.innerHTML = `
        <div class="area-lang-top">
          <span class="area-lang-name">${escapeHtml(lang.flag)} ${escapeHtml(lang.name)}</span>
          <span class="area-lang-count">${escapeHtml(lang.statusLabel || '')}</span>
        </div>
        <div class="area-lang-native">${escapeHtml(lang.nativeName)} · ${escapeHtml(lang.region || '')}</div>
      `;
      card.addEventListener('click', () => {
        closeLangModal();
        switchLanguage(lang.id, true);
      });
      grid.appendChild(card);
    });
    body.appendChild(section);
  });
}

function updateScrollerButtons(scroller) {
  if (!scroller) return;
  const wrap = scroller.closest('.hscroll-wrap');
  if (!wrap) return;
  const prevBtn = wrap.querySelector('.hscroll-btn.prev');
  const nextBtn = wrap.querySelector('.hscroll-btn.next');
  const maxScroll = scroller.scrollWidth - scroller.clientWidth;
  if (prevBtn) prevBtn.classList.toggle('hidden', scroller.scrollLeft <= 4);
  if (nextBtn) nextBtn.classList.toggle('hidden', maxScroll <= 4 || scroller.scrollLeft >= maxScroll - 4);
}

function refreshHorizontalScrollers() {
  requestAnimationFrame(() => {
    ['langSwitcher', 'sceneShelf'].forEach(id => {
      updateScrollerButtons(document.getElementById(id));
    });
  });
}

function setupHorizontalScrollers() {
  document.querySelectorAll('.hscroll-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      const targetId = btn.dataset.scrollTarget;
      const dir = Number(btn.dataset.dir || 1);
      const scroller = document.getElementById(targetId);
      if (!scroller) return;
      const step = Math.max(220, Math.round(scroller.clientWidth * 0.65));
      scroller.scrollBy({ left: dir * step, behavior: 'smooth' });
    });
  });

  ['langSwitcher', 'sceneShelf'].forEach(id => {
    const scroller = document.getElementById(id);
    if (!scroller) return;
    scroller.addEventListener('scroll', () => updateScrollerButtons(scroller), { passive: true });
    scroller.addEventListener('wheel', e => {
      if (Math.abs(e.deltaY) > Math.abs(e.deltaX) && scroller.scrollWidth > scroller.clientWidth) {
        e.preventDefault();
        scroller.scrollLeft += e.deltaY;
      }
    }, { passive: false });
  });

  window.addEventListener('resize', refreshHorizontalScrollers);
}

function openLangModal() {
  renderLangModal();
  document.getElementById('langModal')?.classList.remove('hidden');
}

function closeLangModal() {
  document.getElementById('langModal')?.classList.add('hidden');
}

// -------------------- Free MP3 Download Modal --------------------
function getLangMp3Tracks(lang) {
  if (!lang || !lang.mp3 || !Array.isArray(lang.mp3.tracks)) return [];
  return lang.mp3.tracks.filter(t => t && t.url);
}

function updateMp3ButtonState(lang) {
  const tracks = getLangMp3Tracks(lang);
  const isReady = tracks.length > 0;
  const headerBtn = document.getElementById('openMp3ModalBtn');
  const badgeEl = document.getElementById('mp3BtnBadge');
  const inlineBtn = document.getElementById('inlineMp3Btn');

  if (headerBtn) {
    headerBtn.classList.toggle('is-soon', !isReady);
    headerBtn.title = isReady
      ? `${lang.name}の無料MP3音声をダウンロード（${tracks.length}件）`
      : `${lang.name}のMP3音声は順次公開予定`;
  }
  if (badgeEl) {
    badgeEl.textContent = isReady ? 'FREE' : '準備中';
  }
  if (inlineBtn) {
    inlineBtn.classList.toggle('is-soon', !isReady);
    inlineBtn.textContent = isReady ? '🎧 無料MP3' : '🎧 MP3(準備中)';
  }
}

function renderMp3Modal() {
  const body = document.getElementById('mp3ModalBody');
  const titleEl = document.getElementById('mp3ModalTitle');
  const subEl = document.getElementById('mp3ModalSub');
  const lang = state.currentLang;
  if (!body || !lang) return;

  const tracks = getLangMp3Tracks(lang);
  if (titleEl) titleEl.textContent = `🎧 ${lang.flag} ${lang.name} 聞き流し＆無料MP3`;
  if (subEl) subEl.textContent = 'この画面での連続聞き流しと、オフライン用無料MP3ダウンロードが使えます';

  body.innerHTML = '';

  if (tracks.length > 0) {
    const streamCard = document.createElement('div');
    streamCard.className = 'mp3-stream-card';
    const isPlaying = Boolean(state.isPlayingAll);
    streamCard.innerHTML = `
      <div class="mp3-stream-info">
        <div class="mp3-stream-title">🔊 アプリ内で今すぐ連続聞き流し</div>
        <div class="mp3-stream-desc">ダウンロード不要で、${escapeHtml(lang.name)}のフレーズをこの画面のまま自動連続再生します。</div>
      </div>
      <button type="button" class="btn-primary mp3-play-now-btn${isPlaying ? ' is-playing' : ''}">${isPlaying ? '■ 連続聞き流しを停止する' : '▶ この画面で連続聞き流しを始める'}</button>
    `;
    streamCard.querySelector('.mp3-play-now-btn')?.addEventListener('click', () => {
      if (state.isPlayingAll) {
        stopAudio();
        showToast('■ 連続聞き流しを停止しました');
        closeMp3Modal();
      } else {
        closeMp3Modal();
        switchMode('phrases');
        playAllFiltered();
      }
    });
    body.appendChild(streamCard);

    const list = document.createElement('div');
    list.className = 'mp3-track-list';
    const isHttpOrigin = typeof window !== 'undefined' && /^https?:$/.test(window.location.protocol);
    const activeSeries = state.currentSeries || 'daily';
    const sortedTracks = [...tracks].sort((a, b) => {
      const aMatch = (a.series || 'daily') === activeSeries ? 0 : 1;
      const bMatch = (b.series || 'daily') === activeSeries ? 0 : 1;
      return aMatch - bMatch;
    });
    sortedTracks.forEach(track => {
      const trackSeries = track.series || 'daily';
      const isCurrentSeries = trackSeries === activeSeries && getLangSeriesIds(lang).length > 1;
      const sMeta = getSeriesMeta(trackSeries);
      const seriesTagHtml = getLangSeriesIds(lang).length > 1
        ? `<span class="mp3-series-tag">${escapeHtml(sMeta.icon || '')} ${escapeHtml(sMeta.shortLabel || trackSeries)}</span>`
        : '';
      const card = document.createElement('div');
      card.className = `mp3-track-card${isCurrentSeries ? ' is-current-series' : ''}`;
      const badgeHtml = track.badge ? `<span class="mp3-track-badge">${escapeHtml(track.badge)}</span>` : '';
      const metaParts = [];
      if (track.duration) metaParts.push(`<span>⏱ ${escapeHtml(track.duration)}</span>`);
      if (track.size) metaParts.push(`<span>💾 ${escapeHtml(track.size)}</span>`);
      metaParts.push('<span>🎵 MP3</span>');

      const proxyBase = (isHttpOrigin && track.filename)
        ? `/api/audio/${encodeURIComponent(track.filename)}`
        : track.url;
      const streamUrl = proxyBase;
      const downloadUrl = (isHttpOrigin && track.filename)
        ? `${proxyBase}?download=1`
        : track.url;

      card.innerHTML = `
        <div class="mp3-track-top">
          <div>
            <div class="mp3-track-title-row">
              ${seriesTagHtml}
              <span class="mp3-track-title">${escapeHtml(track.title)}</span>
              ${badgeHtml}
            </div>
            ${track.desc ? `<div class="mp3-track-desc">${escapeHtml(track.desc)}</div>` : ''}
          </div>
        </div>
        <div class="mp3-preview-wrap">
          <div class="mp3-preview-label">🎧 MP3をその場で試聴する（ネイティブ音声）</div>
          <audio class="mp3-audio-player" controls preload="none" src="${escapeHtml(streamUrl)}">
            お使いのブラウザは音声再生に対応していません。
          </audio>
        </div>
        <div class="mp3-track-bottom">
          <div class="mp3-track-meta">${metaParts.join('')}</div>
          <a class="mp3-download-btn" href="${escapeHtml(downloadUrl)}" download="${escapeHtml(track.filename || '')}">
            ⬇ 無料ダウンロード
          </a>
        </div>
      `;
      const audioEl = card.querySelector('.mp3-audio-player');
      audioEl?.addEventListener('play', () => {
        if (state.isPlayingAll) stopAudio();
        body.querySelectorAll('.mp3-audio-player').forEach(other => {
          if (other !== audioEl && !other.paused) other.pause();
        });
      });
      const dlLink = card.querySelector('.mp3-download-btn');
      dlLink?.addEventListener('click', () => {
        showToast(`🎧 ${track.title} のダウンロードを開始しました`);
      });
      list.appendChild(card);
    });
    body.appendChild(list);

    if (lang.youtubeUrl) {
      const ytCard = document.createElement('div');
      ytCard.className = 'mp3-youtube-card';
      ytCard.innerHTML = `
        <div class="mp3-stream-info">
          <div class="mp3-stream-title">📺 YouTubeで字幕付き聞き流し動画を見る</div>
          <div class="mp3-stream-desc">ネイティブ表現・読み方・日本語訳を画面で確認しながら聞き流せます。</div>
        </div>
        <a class="mp3-youtube-btn" href="${escapeHtml(lang.youtubeUrl)}" target="_blank" rel="noopener noreferrer">▶ YouTubeで開く</a>
      `;
      body.appendChild(ytCard);
    }

    const tips = document.createElement('div');
    tips.className = 'mp3-tips-box';
    tips.innerHTML = '💡 <strong>おすすめ活用法：</strong>スマホの「ファイル」アプリや音楽プレイヤーに保存しておくと、<strong>海外旅行の飛行機内や地下鉄などオフライン環境</strong>でも通信量ゼロで聞き流せます。登録不要・完全無料です。<br><span class="mp3-tips-note">※ YouTubeアプリやSNS内ブラウザから開いている場合、ダウンロードできないことがあります。その際は右上のメニューから <strong>「Safari / Chrome で開く」</strong> を選んでから保存してください。</span>';
    body.appendChild(tips);
  } else {
    const empty = document.createElement('div');
    empty.className = 'mp3-empty-state';
    const readyLangs = state.isAllLangMode
      ? state.languages.filter(l => getLangMp3Tracks(l).length > 0)
      : [];
    const readyHtml = readyLangs.length
      ? `
        <div class="mp3-ready-langs">
          <div class="mp3-ready-label">現在MP3配布中の言語（クリックで切り替え）</div>
          <div class="mp3-ready-chips">
            ${readyLangs.map(l => `<button type="button" class="btn-ghost mp3-switch-ready" data-lang-id="${escapeHtml(l.id)}">${escapeHtml(l.flag)} ${escapeHtml(l.shortName || l.name)}</button>`).join('')}
          </div>
        </div>
      `
      : '';

    const isPlaying = Boolean(state.isPlayingAll);
    empty.innerHTML = `
      <div class="mp3-empty-icon">🎙️</div>
      <div class="mp3-empty-title">${escapeHtml(lang.flag)} ${escapeHtml(lang.name)} のMP3音声は現在制作中です</div>
      <div class="mp3-empty-desc">
        ネイティブ音声の聞き流しMP3を順次追加しています。<br />
        今すぐ聴きたい場合は、このアプリ内の「▶ 連続聞き流し」で全フレーズを連続再生できます。
      </div>
      <button type="button" class="btn-primary mp3-play-now-btn${isPlaying ? ' is-playing' : ''}">${isPlaying ? '■ 連続聞き流しを停止する' : '▶ この画面で連続聞き流しを始める'}</button>
      ${readyHtml}
    `;
    empty.querySelector('.mp3-play-now-btn')?.addEventListener('click', () => {
      if (state.isPlayingAll) {
        stopAudio();
        showToast('■ 連続聞き流しを停止しました');
        closeMp3Modal();
      } else {
        closeMp3Modal();
        switchMode('phrases');
        playAllFiltered();
      }
    });
    empty.querySelectorAll('.mp3-switch-ready').forEach(btn => {
      btn.addEventListener('click', async () => {
        const targetId = btn.dataset.langId;
        if (!targetId) return;
        await switchLanguage(targetId, true);
        renderMp3Modal();
      });
    });
    body.appendChild(empty);
  }
}

function openMp3Modal() {
  renderMp3Modal();
  document.getElementById('mp3Modal')?.classList.remove('hidden');
}

function closeMp3Modal() {
  document.querySelectorAll('#mp3Modal .mp3-audio-player').forEach(audio => {
    try {
      audio.pause();
    } catch (_) {}
  });
  document.getElementById('mp3Modal')?.classList.add('hidden');
}

async function loadSeriesData(lang, seriesId) {
  const cacheKey = `${lang.id}::${seriesId}`;
  let cached = state.langCache[cacheKey];
  if (!cached) {
    const phrasesPath = seriesId === 'daily'
      ? `/data/${lang.id}/phrases.json?v=10`
      : `/data/${lang.id}/phrases-${seriesId}.json?v=10`;
    const [phrasesRes, dialoguesRes] = await Promise.all([
      fetch(phrasesPath, { cache: 'no-cache' }),
      fetch(`/data/${lang.id}/dialogues.json?v=10`, { cache: 'no-cache' })
    ]);
    if (!phrasesRes.ok) {
      throw new Error(`Failed to fetch ${phrasesPath}: ${phrasesRes.status}`);
    }
    const phrasesData = await phrasesRes.json();
    const dialoguesData = dialoguesRes.ok ? await dialoguesRes.json() : { dialogues: [] };
    cached = {
      scenes: phrasesData.scenes || [],
      phrases: phrasesData.phrases || [],
      basics: phrasesData.basics || [],
      dialogues: dialoguesData.dialogues || []
    };
    state.langCache[cacheKey] = cached;
  }
  return cached;
}

async function switchSeries(seriesId, updateUrl = true) {
  const lang = state.currentLang;
  if (!lang) return;
  const available = getLangSeriesIds(lang);
  const targetSeries = available.includes(seriesId) ? seriesId : available[0];

  stopAudio();
  stopListening();
  stopQuickTimer();

  state.currentSeries = targetSeries;
  state.selectedScene = 'all';
  state.basicsOpen = false;
  state.searchQuery = '';
  const searchEl = document.getElementById('searchInput');
  if (searchEl) searchEl.value = '';

  applyLanguageTheme(lang);
  renderSeriesSwitcher();

  if (updateUrl) {
    try {
      const url = new URL(window.location.href);
      if (targetSeries === 'daily') url.searchParams.delete('series');
      else url.searchParams.set('series', targetSeries);
      window.history.replaceState({}, '', url.toString());
    } catch (_) {}
  }

  try {
    const cached = await loadSeriesData(lang, targetSeries);
    state.scenes = cached.scenes;
    state.sceneMap = {};
    state.scenes.forEach(s => { state.sceneMap[s.id] = s; });
    state.phrases = shuffleArray(cached.phrases);
    state.basics = cached.basics || [];
    state.dialogues = cached.dialogues;
    state.selectedDialogueId = state.dialogues.length ? state.dialogues[0].id : '';
  } catch (err) {
    console.error(err);
    showToast(`${lang.name}（${getSeriesMeta(targetSeries).shortLabel}）の読み込みに失敗しました`);
    return;
  }

  loadStorage();
  if (speechSynthOk) loadVoices();
  populateSceneSelects();
  updateGlobalProgress();

  const metaEl = document.getElementById('sceneCountMeta');
  if (metaEl) metaEl.textContent = `全${state.scenes.length}シーン・${state.phrases.length}フレーズ`;

  if (state.mode === 'phrases') renderPhrasesMode();
  else if (state.mode === 'quick') buildQuickQueue(false);
  else if (state.mode === 'pronounce') buildPronounceQueue(false);
  else if (state.mode === 'dialogue') startDialogue(state.selectedDialogueId, false);
  refreshHorizontalScrollers();
}

async function switchLanguage(langId, updateUrl = true, preferredSeries = null) {
  const lang = state.languages.find(l => l.id === langId) || state.languages[0];
  if (!lang) return;

  stopAudio();
  stopListening();
  stopQuickTimer();

  const availableSeries = getLangSeriesIds(lang);
  const nextSeries = (preferredSeries && availableSeries.includes(preferredSeries))
    ? preferredSeries
    : (availableSeries.includes(state.currentSeries) ? state.currentSeries : availableSeries[0]);

  state.currentLang = lang;
  state.currentSeries = nextSeries;
  state.activeAreaId = lang.area || (state.areas[0] && state.areas[0].id) || '';
  state.selectedScene = 'all';
  state.basicsOpen = false;
  state.searchQuery = '';
  const searchEl = document.getElementById('searchInput');
  if (searchEl) searchEl.value = '';

  applyLanguageTheme(lang);
  updateMp3ButtonState(lang);
  renderAreaSwitcher();
  renderLangSwitcher();
  renderSeriesSwitcher();

  if (updateUrl && state.isAllLangMode) {
    try {
      const url = new URL(window.location.href);
      url.searchParams.set('lang', lang.id);
      url.searchParams.set('all', '1');
      if (nextSeries === 'daily') url.searchParams.delete('series');
      else url.searchParams.set('series', nextSeries);
      window.history.replaceState({}, '', url.toString());
    } catch (_) {}
  } else if (updateUrl) {
    try {
      const url = new URL(window.location.href);
      if (nextSeries === 'daily') url.searchParams.delete('series');
      else url.searchParams.set('series', nextSeries);
      window.history.replaceState({}, '', url.toString());
    } catch (_) {}
  }
  if (state.isAllLangMode) {
    try {
      localStorage.setItem(STORAGE_LAST_LANG, lang.id);
    } catch (_) {}
  }

  try {
    const cached = await loadSeriesData(lang, nextSeries);
    state.scenes = cached.scenes;
    state.sceneMap = {};
    state.scenes.forEach(s => { state.sceneMap[s.id] = s; });
    state.phrases = shuffleArray(cached.phrases);
    state.basics = cached.basics || [];
    state.dialogues = cached.dialogues;
    state.selectedDialogueId = state.dialogues.length ? state.dialogues[0].id : '';
  } catch (err) {
    console.error(err);
    showToast(`${lang.name}データの読み込みに失敗しました`);
    return;
  }

  loadStorage();
  if (speechSynthOk) loadVoices();
  populateSceneSelects();
  updateGlobalProgress();

  const metaEl = document.getElementById('sceneCountMeta');
  if (metaEl) metaEl.textContent = `全${state.scenes.length}シーン・${state.phrases.length}フレーズ`;

  if (state.mode === 'phrases') renderPhrasesMode();
  else if (state.mode === 'quick') buildQuickQueue(false);
  else if (state.mode === 'pronounce') buildPronounceQueue(false);
  else if (state.mode === 'dialogue') startDialogue(state.selectedDialogueId, false);
  refreshHorizontalScrollers();
}

async function init() {
  if (!SpeechRec) {
    document.getElementById('speechWarning')?.classList.remove('hidden');
  }

  if (speechSynthOk) {
    window.speechSynthesis.onvoiceschanged = loadVoices;
  }

  document.getElementById('copyLangLinkBtn')?.addEventListener('click', async () => {
    const langId = (state.currentLang && state.currentLang.id) || 'en';
    const series = state.currentSeries || 'daily';
    const qs = series !== 'daily' ? `?series=${encodeURIComponent(series)}` : '';
    const url = `${window.location.origin}/${langId}/${qs}`;
    try {
      await navigator.clipboard.writeText(url);
      showToast(`専用URLをコピーしました（/${langId}/${qs}）`);
    } catch (_) {
      showToast(url);
    }
  });

  document.getElementById('openLangModalBtn')?.addEventListener('click', openLangModal);
  document.getElementById('closeLangModalBtn')?.addEventListener('click', closeLangModal);
  document.getElementById('langModal')?.addEventListener('click', e => {
    if (e.target && e.target.id === 'langModal') closeLangModal();
  });

  document.getElementById('openMp3ModalBtn')?.addEventListener('click', openMp3Modal);
  document.getElementById('inlineMp3Btn')?.addEventListener('click', openMp3Modal);
  document.getElementById('closeMp3ModalBtn')?.addEventListener('click', closeMp3Modal);
  document.getElementById('mp3Modal')?.addEventListener('click', e => {
    if (e.target && e.target.id === 'mp3Modal') closeMp3Modal();
  });

  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      closeLangModal();
      closeMp3Modal();
      document.getElementById('installModal')?.classList.add('hidden');
    }
  });

  setupPwaInstall();
  setupHorizontalScrollers();
  bindEvents();

  const params = new URLSearchParams(window.location.search);
  state.isAllLangMode = params.get('all') === '1';
  document.body.classList.toggle('all-lang-mode', state.isAllLangMode);

  try {
    const res = await fetch('/data/languages.json?v=10', { cache: 'no-cache' });
    const manifest = await res.json();
    state.seriesCatalog = manifest.seriesCatalog || DEFAULT_SERIES_CATALOG;
    state.areas = manifest.areas || [];
    state.languages = manifest.languages || [];
    const openBtn = document.getElementById('openLangModalBtn');
    if (openBtn) openBtn.textContent = '🌐 言語一覧';

    const paramLang = params.get('lang');
    const paramSeries = params.get('series') || '';
    const fixedLang = document.documentElement.dataset.fixedLang || '';

    // Legacy ?lang=xx redirect to clean dedicated path /xx/ (unless in ?all=1 admin mode)
    if (!state.isAllLangMode && !fixedLang && paramLang && state.languages.some(l => l.id === paramLang)) {
      const nextParams = new URLSearchParams(params);
      nextParams.delete('lang');
      const qs = nextParams.toString();
      window.location.replace(`/${paramLang}/${qs ? `?${qs}` : ''}`);
      return;
    }

    let savedLang = '';
    try { savedLang = localStorage.getItem(STORAGE_LAST_LANG) || ''; } catch (_) {}

    let initialId;
    if (state.isAllLangMode) {
      initialId = (paramLang && state.languages.some(l => l.id === paramLang))
        ? paramLang
        : ((fixedLang && state.languages.some(l => l.id === fixedLang))
          ? fixedLang
          : ((savedLang && state.languages.some(l => l.id === savedLang)) ? savedLang : (manifest.defaultLang || 'en')));
    } else {
      initialId = (fixedLang && state.languages.some(l => l.id === fixedLang))
        ? fixedLang
        : (manifest.defaultLang || 'en');
    }

    await switchLanguage(initialId, state.isAllLangMode, paramSeries || null);
    if (params.get('mp3') === '1') {
      openMp3Modal();
    }
  } catch (err) {
    console.error(err);
    showToast('言語一覧の読み込みに失敗しました');
  }
}

window.addEventListener('message', e => {
  if (e.origin !== window.location.origin) return;
  if (e.data && e.data.type === 'pause') {
    stopAudio();
    stopListening();
    stopQuickTimer();
  }
});

/* ==================== PWA INSTALL & SERVICE WORKER ==================== */
let deferredInstallPrompt = null;
window.addEventListener('beforeinstallprompt', e => {
  e.preventDefault();
  deferredInstallPrompt = e;
  window.dispatchEvent(new CustomEvent('world-daily-install-ready'));
});

function setupPwaInstall() {
  const STORAGE_BANNER_DISMISSED = 'world_daily_install_dismissed_v1';
  const DISMISS_TTL_MS = 3 * 24 * 60 * 60 * 1000; // 3 days

  const installChipBtn = document.getElementById('installChipBtn');
  const installBanner = document.getElementById('installBanner');
  const installBannerTitle = document.getElementById('installBannerTitle');
  const installBannerDesc = document.getElementById('installBannerDesc');
  const installActionBtn = document.getElementById('installActionBtn');
  const installDismissBtn = document.getElementById('installDismissBtn');

  const installModal = document.getElementById('installModal');
  const installModalSteps = document.getElementById('installModalSteps');
  const installModalNote = document.getElementById('installModalNote');
  const installModalClose = document.getElementById('installModalClose');

  const isEmbedded = document.body.classList.contains('embedded');

  function isStandalone() {
    return (
      window.matchMedia('(display-mode: standalone)').matches ||
      window.navigator.standalone === true
    );
  }

  function getPlatformInfo() {
    const ua = navigator.userAgent || '';
    const isIOS =
      /iPad|iPhone|iPod/.test(ua) ||
      (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
    const isAndroid = /Android/i.test(ua);
    const isTouchTablet =
      navigator.maxTouchPoints > 1 &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(pointer: coarse)').matches;
    const isMobileOrTablet = isIOS || isAndroid || /Mobile|Tablet/i.test(ua) || isTouchTablet;
    const isIOSSafari =
      isIOS && /Safari/i.test(ua) && !/CriOS|FxiOS|EdgiOS|OPiOS|Line|FBAN|FBAV|Instagram/i.test(ua);
    return { isIOS, isAndroid, isMobile: isMobileOrTablet, isMobileOrTablet, isIOSSafari };
  }

  function isBannerDismissedRecently() {
    try {
      const ts = Number(localStorage.getItem(STORAGE_BANNER_DISMISSED) || '0');
      return ts > 0 && Date.now() - ts < DISMISS_TTL_MS;
    } catch {
      return false;
    }
  }

  function showInstallBanner(mode) {
    const { isMobileOrTablet } = getPlatformInfo();
    if (isEmbedded || isStandalone() || !isMobileOrTablet || isBannerDismissedRecently()) return;
    if (!installBanner) return;

    if (mode === 'native') {
      if (installBannerTitle) installBannerTitle.textContent = 'アプリとしてインストール';
      if (installBannerDesc) installBannerDesc.textContent = 'ホーム画面から1タップ起動・日常フレーズをサクッと学習';
      if (installActionBtn) installActionBtn.textContent = '📲 インストール';
    } else {
      if (installBannerTitle) installBannerTitle.textContent = 'ホーム画面に追加してアプリ化';
      if (installBannerDesc) installBannerDesc.textContent = 'ホーム画面から1タップで日常フレーズを学習';
      if (installActionBtn) installActionBtn.textContent = '📲 追加方法';
    }
    installBanner.classList.remove('hidden');
  }

  function hideInstallBanner(remember = false) {
    installBanner?.classList.add('hidden');
    if (remember) {
      try {
        localStorage.setItem(STORAGE_BANNER_DISMISSED, String(Date.now()));
      } catch {
        // ignore
      }
    }
  }

  function openInstallGuide() {
    const { isIOS, isIOSSafari, isAndroid } = getPlatformInfo();
    let stepsHtml = '';
    let noteText = '';

    if (isIOS) {
      stepsHtml = `
        <li>
          <span class="install-step-num">1</span>
          <div>画面下の <strong>共有ボタン（□↑）</strong> をタップします（iPad は右上）。</div>
        </li>
        <li>
          <span class="install-step-num">2</span>
          <div>メニューを少し下にスクロールして <strong>「ホーム画面に追加」</strong> をタップします。</div>
        </li>
        <li>
          <span class="install-step-num">3</span>
          <div>右上の <strong>「追加」</strong> をタップすると、ホーム画面にアイコンが作成されます。</div>
        </li>
      `;
      if (!isIOSSafari) {
        noteText = '※ 現在のブラウザでは追加メニューが出ない場合があります。右下のコンパスアイコン等から Safari で開き直してお試しください。';
      }
    } else if (isAndroid) {
      stepsHtml = `
        <li>
          <span class="install-step-num">1</span>
          <div>ブラウザ右上の <strong>メニュー（⋮）</strong> をタップします。</div>
        </li>
        <li>
          <span class="install-step-num">2</span>
          <div><strong>「アプリをインストール」</strong> または <strong>「ホーム画面に追加」</strong> をタップします。</div>
        </li>
      `;
    } else {
      stepsHtml = `
        <li>
          <span class="install-step-num">1</span>
          <div>アドレスバー右側の <strong>インストールアイコン（💻↓）</strong> またはブラウザメニューを開きます。</div>
        </li>
        <li>
          <span class="install-step-num">2</span>
          <div><strong>「アプリとしてインストール」</strong> を選ぶと専用ウィンドウで起動できます。</div>
        </li>
      `;
    }

    if (installModalSteps) installModalSteps.innerHTML = stepsHtml;
    if (installModalNote) {
      installModalNote.textContent = noteText;
      installModalNote.classList.toggle('hidden', !noteText);
    }
    installModal?.classList.remove('hidden');
  }

  async function triggerInstall() {
    if (deferredInstallPrompt) {
      deferredInstallPrompt.prompt();
      try {
        const choice = await deferredInstallPrompt.userChoice;
        if (choice.outcome === 'accepted') {
          hideInstallBanner(true);
          installChipBtn?.classList.add('hidden');
        }
      } catch {
        // ignore
      }
      deferredInstallPrompt = null;
      return;
    }
    openInstallGuide();
  }

  installChipBtn?.addEventListener('click', triggerInstall);
  installActionBtn?.addEventListener('click', triggerInstall);
  installDismissBtn?.addEventListener('click', () => hideInstallBanner(true));
  installModalClose?.addEventListener('click', () => installModal?.classList.add('hidden'));
  installModal?.addEventListener('click', e => {
    if (e.target === installModal) installModal.classList.add('hidden');
  });

  function onNativeInstallReady() {
    const { isMobileOrTablet } = getPlatformInfo();
    if (!isEmbedded && !isStandalone() && isMobileOrTablet) {
      installChipBtn?.classList.remove('hidden');
      showInstallBanner('native');
    }
  }

  window.addEventListener('world-daily-install-ready', onNativeInstallReady);

  window.addEventListener('appinstalled', () => {
    deferredInstallPrompt = null;
    hideInstallBanner(true);
    installChipBtn?.classList.add('hidden');
    showToast('ホーム画面にアプリを追加しました！');
  });

  const { isIOS, isMobileOrTablet } = getPlatformInfo();
  if (isEmbedded || isStandalone() || !isMobileOrTablet) {
    installChipBtn?.classList.add('hidden');
    hideInstallBanner(false);
  } else if (deferredInstallPrompt) {
    onNativeInstallReady();
  } else {
    installChipBtn?.classList.remove('hidden');
    if (isIOS) {
      setTimeout(() => showInstallBanner('ios'), 900);
    } else {
      setTimeout(() => {
        if (!deferredInstallPrompt) showInstallBanner('ios');
      }, 2500);
    }
  }

  if ('serviceWorker' in navigator) {
    const hadController = Boolean(navigator.serviceWorker.controller);
    let refreshing = false;
    navigator.serviceWorker.addEventListener('controllerchange', () => {
      if (hadController && !refreshing) {
        refreshing = true;
        window.location.reload();
      }
    });
    navigator.serviceWorker
      .register('/sw.js', { scope: '/', updateViaCache: 'none' })
      .then(reg => {
        reg.update().catch(() => {});
      })
      .catch(() => {});
  }
}

document.addEventListener('DOMContentLoaded', init);
