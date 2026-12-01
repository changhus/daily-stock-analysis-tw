import type { UiLanguage } from '../i18n/uiText';

type StrategyText = { name: string; description: string };

export type LocalizableSkill = { id: string; name: string; description: string };

type MessageSkillSource = {
  skills?: string[];
  skill?: string;
  skillNames?: string[];
  skillName?: string;
};

/**
 * Display text for the bundled strategies in `strategies/*.yaml`.
 *
 * The skills API returns the YAML `display_name` / `description`, which are
 * Chinese only. `zh` mirrors the bundled YAML so a skill is only translated
 * while the API still returns the bundled text; a user override or custom
 * skill with the same id keeps whatever text the API returns.
 */
export const BUILTIN_STRATEGY_TEXT: Record<string, Record<UiLanguage, StrategyText>> = {
  bottom_volume: {
    zh: { name: '底部帶量', description: '檢測長期下跌後底部帶量信號，潛在趨勢反轉信號。' },
    en: { name: 'Bottom Volume Surge', description: 'Detects a volume surge at the bottom after a prolonged decline, a potential trend-reversal signal.' },
  },
  box_oscillation: {
    zh: { name: '箱體震盪', description: '識別價格箱體區間，在箱底買進、箱頂減碼，適用於橫盤震盪行情。' },
    en: { name: 'Box Range Trading', description: 'Identifies the price box range: buy near the bottom and trim near the top. Suited to sideways markets.' },
  },
  bull_trend: {
    zh: { name: '預設多頭趨勢', description: '預設個股分析優先策略，識別多頭排列、趨勢延續與回測低接機會。' },
    en: { name: 'Default Bull Trend', description: 'Default stock analysis strategy: identifies bullish moving-average alignment, trend continuation and pullback entry opportunities.' },
  },
  chan_theory: {
    zh: { name: '纏論', description: '基於纏論筆、線段、中樞結構，判斷趨勢級別、買賣點與背馳信號。' },
    en: { name: 'Chan Theory', description: 'Uses Chan Theory strokes, segments and pivots to judge trend level, buy/sell points and divergence signals.' },
  },
  dragon_head: {
    zh: { name: '龍頭策略', description: '族群輪動中識別龍頭股。適用於族群啟動或行業催化劑出現時。' },
    en: { name: 'Dragon Head', description: 'Identifies sector-leading stocks during sector rotation. Suited to sector breakouts or new industry catalysts.' },
  },
  emotion_cycle: {
    zh: { name: '情緒週期', description: '基於市場情緒、換手率與量價結構，識別情緒低點（恐慌底）與情緒高點（狂熱頂），逆情緒佈局。' },
    en: { name: 'Sentiment Cycle', description: 'Uses market sentiment, turnover and price-volume structure to spot sentiment lows (panic bottoms) and highs (euphoric tops) for contrarian positioning.' },
  },
  event_driven: {
    zh: { name: '事件驅動', description: '圍繞業績、政策、併購、訂單、產品發佈等事件，評估催化強度、兌現概率和風險邊界。' },
    en: { name: 'Event Driven', description: 'Assesses catalyst strength, likelihood of realization and risk boundaries around earnings, policy, M&A, orders and product launches.' },
  },
  expectation_repricing: {
    zh: { name: '預期重估', description: '分析業績預期、政策預期和估值預期的變化，尋找預期差修復或預期過熱後的回落風險。' },
    en: { name: 'Expectation Repricing', description: 'Analyzes shifts in earnings, policy and valuation expectations to find expectation-gap recovery or pullback risk after overheated expectations.' },
  },
  growth_quality: {
    zh: { name: '成長品質', description: '結合收入利潤增長、ROE、現金流和行業空間，識別高品質成長股與成長失速風險。' },
    en: { name: 'Growth Quality', description: 'Combines revenue and profit growth, ROE, cash flow and industry headroom to identify high-quality growth stocks and growth-stall risk.' },
  },
  hot_theme: {
    zh: { name: '熱點題材', description: '跟蹤政策、產業和市場熱點，判斷題材強度、族群擴散和個股相對強弱。' },
    en: { name: 'Hot Theme', description: 'Tracks policy, industry and market hot spots to judge theme strength, sector spillover and the relative strength of individual stocks.' },
  },
  ma_golden_cross: {
    zh: { name: '均線金叉', description: '檢測均線金叉配合量能確認信號，經典的趨勢反轉/延續信號。' },
    en: { name: 'MA Golden Cross', description: 'Detects moving-average golden crosses confirmed by volume, a classic trend reversal/continuation signal.' },
  },
  one_yang_three_yin: {
    zh: { name: '一陽夾三陰', description: '檢測一陽夾三陰K線整理形態，趨勢延續入場信號。' },
    en: { name: 'One Yang Three Yin', description: 'Detects the one-yang-three-yin candlestick consolidation pattern, a trend-continuation entry signal.' },
  },
  shrink_pullback: {
    zh: { name: '量縮回測', description: '檢測量縮回測均線支撐信號，趨勢延續的理想入場點。' },
    en: { name: 'Shrink Volume Pullback', description: 'Detects low-volume pullbacks to moving-average support, an ideal trend-continuation entry point.' },
  },
  volume_breakout: {
    zh: { name: '帶量突破', description: '檢測帶量突破阻力位信號。適用於股價接近已知阻力位時。' },
    en: { name: 'Volume Breakout', description: 'Detects breakouts above resistance on rising volume. Suited to prices approaching a known resistance level.' },
  },
  wave_theory: {
    zh: { name: '波浪理論', description: '基於艾略特波浪理論的推動浪與調整浪結構，判斷當前所處浪型與潛在目標價。' },
    en: { name: 'Elliott Wave Theory', description: 'Uses Elliott Wave impulse and corrective structures to judge the current wave and potential price targets.' },
  },
  bollinger_squeeze: {
    zh: { name: '布林帶收口突破', description: '識別布林帶帶寬極值收口後的帶量方向突破，結合ATR波動擴張與ADX確認趨勢啟動。' },
    en: { name: 'Bollinger Squeeze', description: 'Detects directional volume breakouts after extreme Bollinger bandwidth compression using ATR expansion and ADX confirmation.' },
  },
  rsi_mean_reversion: {
    zh: { name: 'RSI/KDJ 均值迴歸', description: '在震盪市利用ADX過濾強趨勢，結合RSI超賣、KDJ低位金叉與布林帶下軌偏離捕捉均值迴歸機會。' },
    en: { name: 'RSI/KDJ Mean Reversion', description: 'Filters strong trends with ADX in sideways markets and captures rebound setups via RSI oversold, low KDJ crosses, and lower-band deviations.' },
  },
  turtle_donchian: {
    zh: { name: '海龜唐奇安趨勢', description: '經典海龜交易法則，以20日唐奇安高點突破入場、10日低點或2倍ATR動態停損並按波動率控制倉位。' },
    en: { name: 'Turtle Donchian', description: 'Classic Turtle rule system entering on 20-day Donchian breakouts with 10-day low or 2x ATR stops and volatility-sized risk.' },
  },
  momentum_quality: {
    zh: { name: '動量低波複合因子', description: '融合20/60日價格動量、年化波動率與最大回撤約束，輔以VWAP/OBV資金流確認的中期量化多因子策略。' },
    en: { name: 'Momentum Low-Vol Quality', description: 'Blends 20/60-day momentum with annualized volatility and max-drawdown limits, confirmed by VWAP and OBV money flow.' },
  },
  vcp_breakout: {
    zh: { name: 'VCP 波動收斂突破', description: '基於Minervini波動收斂形態，篩選多頭排列中振幅與成交量逐級收斂、緊貼階段高點蓄勢突破的強勢股。' },
    en: { name: 'VCP Breakout', description: 'Based on Minervini Volatility Contraction Pattern, screens Stage-2 leaders with tightening range and dry volume near highs.' },
  },
};

export type StrategyCategoryId = 'all' | 'quant' | 'trend' | 'pattern_reversal' | 'framework';

export const BUILTIN_STRATEGY_CATEGORIES: readonly StrategyCategoryId[] = [
  'all',
  'quant',
  'trend',
  'pattern_reversal',
  'framework',
] as const;

export const STRATEGY_CATEGORY_LABELS: Record<StrategyCategoryId, Record<UiLanguage, string>> = {
  all: { zh: '全部', en: 'All' },
  quant: { zh: '量化因子', en: 'Quant' },
  trend: { zh: '趨勢順勢', en: 'Trend' },
  pattern_reversal: { zh: '形態/反轉', en: 'Pattern & Reversal' },
  framework: { zh: '綜合框架', en: 'Framework' },
};

const STRATEGY_CATEGORY_MAP: Record<string, Exclude<StrategyCategoryId, 'all'>> = {
  bollinger_squeeze: 'quant',
  rsi_mean_reversion: 'quant',
  turtle_donchian: 'quant',
  momentum_quality: 'quant',
  vcp_breakout: 'quant',
  bull_trend: 'trend',
  dragon_head: 'trend',
  ma_golden_cross: 'trend',
  shrink_pullback: 'trend',
  volume_breakout: 'trend',
  bottom_volume: 'pattern_reversal',
  one_yang_three_yin: 'pattern_reversal',
  box_oscillation: 'framework',
  chan_theory: 'framework',
  emotion_cycle: 'framework',
  event_driven: 'framework',
  expectation_repricing: 'framework',
  growth_quality: 'framework',
  hot_theme: 'framework',
  wave_theory: 'framework',
};

const API_CATEGORY_TO_PICKER: Record<string, Exclude<StrategyCategoryId, 'all'>> = {
  quant: 'quant',
  trend: 'trend',
  pattern: 'pattern_reversal',
  reversal: 'pattern_reversal',
  pattern_reversal: 'pattern_reversal',
  framework: 'framework',
  general: 'framework',
};

/** Resolve UI display category bucket for a built-in or custom strategy id. */
export function getStrategyCategory(
  id: string,
  apiCategory?: string | null,
): Exclude<StrategyCategoryId, 'all'> {
  if (typeof apiCategory === 'string') {
    const normalized = apiCategory.trim().toLowerCase();
    if (Object.hasOwn(API_CATEGORY_TO_PICKER, normalized)) {
      return API_CATEGORY_TO_PICKER[normalized];
    }
  }
  if (Object.hasOwn(STRATEGY_CATEGORY_MAP, id)) {
    return STRATEGY_CATEGORY_MAP[id];
  }
  return 'framework';
}

/** Returns the skill with built-in display text translated for the active UI language. */
export function localizeSkill<T extends LocalizableSkill>(skill: T, language: UiLanguage): T {
  // Skill ids come from the API (custom YAML names included), so only look up
  // own keys: ids such as `constructor` must not resolve to Object.prototype.
  if (language === 'zh' || !Object.hasOwn(BUILTIN_STRATEGY_TEXT, skill.id)) {
    return skill;
  }
  const text = BUILTIN_STRATEGY_TEXT[skill.id];
  const localized = text[language];
  return {
    ...skill,
    name: skill.name === text.zh.name ? localized.name : skill.name,
    description: skill.description === text.zh.description ? localized.description : skill.description,
  };
}

/**
 * Localizes a historical/fallback skill display name without treating display
 * names as built-in strategy IDs (prevents custom skills named e.g.
 * `ma_golden_cross` from being mislabeled as the built-in strategy).
 */
export function localizeBuiltInSkillDisplayName(name: string, language: UiLanguage): string {
  if (language === 'en' && name === '通用') {
    return 'General';
  }
  if (language === 'zh' && name === 'General') {
    return '通用';
  }
  const sourceLocale: UiLanguage = language === 'en' ? 'zh' : 'en';
  for (const entry of Object.values(BUILTIN_STRATEGY_TEXT)) {
    if (entry[sourceLocale].name === name) {
      return entry[language].name;
    }
  }
  return name;
}

/** Resolves message skill badges/headers using skill IDs when present and display-name lookup otherwise. */
export function resolveMessageSkillLabels(
  msg: MessageSkillSource,
  language: UiLanguage,
  availableSkills?: ReadonlyArray<LocalizableSkill>,
): string[] {
  const skillIds = msg.skills?.length
    ? msg.skills
    : msg.skill
      ? [msg.skill]
      : [];
  const rawNames = msg.skillNames?.length
    ? msg.skillNames
    : msg.skillName
      ? [msg.skillName]
      : [];

  if (skillIds.length > 0) {
    return skillIds.map((id, index) => {
      const rawName = rawNames[index];
      const matched = availableSkills?.find((skill) => skill.id === id);
      if (matched) {
        return localizeSkill(matched, language).name;
      }
      if (Object.hasOwn(BUILTIN_STRATEGY_TEXT, id)) {
        const entry = BUILTIN_STRATEGY_TEXT[id];
        if (!rawName || rawName === id || rawName === entry.zh.name || rawName === entry.en.name) {
          return entry[language].name;
        }
        return rawName;
      }
      const fallback = rawName || id;
      if (language === 'en' && fallback === '通用') {
        return 'General';
      }
      if (language === 'zh' && fallback === 'General') {
        return '通用';
      }
      return fallback;
    });
  }

  return rawNames.map((name) => localizeBuiltInSkillDisplayName(name, language));
}

/** @deprecated Prefer `resolveMessageSkillLabels` / `localizeBuiltInSkillDisplayName`. */
export function localizeSkillLabel(name: string, language: UiLanguage): string {
  return localizeBuiltInSkillDisplayName(name, language);
}
