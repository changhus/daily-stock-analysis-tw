import type { UiLanguage } from '../../i18n/uiText';
import type { LLMApiSurface, LLMCapabilityCheck, LLMCapabilityCheckResult, SystemConfigFieldSchema } from '../../types/systemConfig';

export interface LlmChannelEditorLocale {
  apiSurfaceOptions: Array<{ value: LLMApiSurface; label: string }>;
  invalidApiSurfaceOption: (value: string) => string;
  runtimeCapabilityOptions: Array<{ value: LLMCapabilityCheck; label: string; hint: string }>;
  capabilityStatusLabels: Record<LLMCapabilityCheckResult['status'], string>;
  runtimeOnlyHermesSecretMessage: string;
  helpDocs: NonNullable<SystemConfigFieldSchema['docs']>;
  modelCountConfigured: (count: number) => string;
  modelCountEmpty: string;
  statusConnected: string;
  statusConnectionFailed: string;
  statusTesting: string;
  missingKeyBadge: string;
  removeChannelTooltip: string;
  channelNameLabel: string;
  protocolLabel: string;
  protocolPlaceholder: string;
  apiSurfaceLabel: string;
  apiSurfacePlaceholder: string;
  baseUrlLabel: string;
  baseUrlOfficialPlaceholder: string;
  configReferenceTitle: string;
  officialSourcesPrefix: string;
  capabilityReferenceDisclaimer: string;
  apiKeyLabel: string;
  apiKeyOllamaPlaceholder: string;
  apiKeyMultiPlaceholder: string;
  fetchModelsLoading: string;
  fetchModelsButton: string;
  discoveryDefaultHint: string;
  discoveredModelsLabel: string;
  manualModelsLabelWithDiscovery: string;
  manualModelsLabelDefault: string;
  manualModelsHintWithDiscovery: string;
  manualModelsHintDefault: string;
  extraManualModelsPrefix: string;
  listSeparator: string;
  testConnectionLoading: string;
  testConnectionButton: string;
  firstModelTestNote: (model: string) => string;
  capabilitySectionTitle: string;
  capabilityHelpTitle: string;
  capabilitySectionDesc: string;
  capabilityCheckLoading: string;
  capabilityCheckButton: string;
  currentConfigOption: (model: string) => string;
  stageLabels: Record<string, string>;
  defaultStageLabel: string;
  errorLabels: Record<string, string>;
  defaultErrorLabel: string;
  troubleshootingHints: Record<string, string>;
  formatErrorDiscoveryHint: string;
  formatErrorChatHint: string;
  emptyResponseDiscoveryHint: string;
  reasonHints: Record<string, string>;
  testModelHintPrefix: (model: string) => string;
  testScopeInfo: string;
  testModelActionHint: string;
  failureSummaryWithError: (prefix: string, summary: string, rawError: string) => string;
  failureSummary: (prefix: string, summary: string) => string;
  defaultFailureSummary: string;
  capabilitySummary: (passed: number, failed: number, skipped: number) => string;
  validationEmptyChannelName: string;
  validationMixedHermesRoute: string;
  validationNonCanonicalRouteAlias: string;
  validationInvalidPrimaryModel: string;
  validationInvalidAgentPrimaryModel: string;
  validationInvalidFallbackModel: string;
  validationInvalidVisionModel: string;
  saveSuccessAi: string;
  saveSuccessChannels: string;
  testLoadingText: string;
  testSuccessText: (resolvedModel?: string | null, latencyMs?: number | null) => string;
  testFailureFallback: string;
  discoveryLoadingText: string;
  discoverySuccessText: (count: number, latencyMs?: number | null) => string;
  discoveryFailureFallback: string;
  capabilityCheckingText: string;
  capabilityNoResultsText: string;
  capabilityFailureFallback: string;
  headerTitle: string;
  headerBadge: string;
  headerDesc: string;
  expandLabel: string;
  collapseLabel: string;
  quickAddTitle: string;
  quickAddDesc: string;
  channelCountBadge: (count: number) => string;
  addChannelButton: string;
  selectProviderPlaceholder: string;
  channelListTitle: string;
  enabledChannelsSummary: (enabled: number, total: number) => string;
  emptyChannelsTitle: string;
  emptyChannelsDesc: string;
  runtimeSectionTitle: string;
  runtimeSectionDesc: string;
  runtimeBadge: string;
  temperatureLabel: string;
  temperatureDesc: string;
  noAvailableModelsNotice: string;
  primaryModelLabel: string;
  primaryModelAutoOption: string;
  agentPrimaryModelLabel: string;
  agentPrimaryModelAutoOption: string;
  fallbackModelsLabel: string;
  fallbackModelsDesc: string;
  visionModelLabel: string;
  visionModelAutoOption: string;
  yamlActiveNotice: string;
  savingButton: string;
  saveAiConfigButton: string;
  saveChannelsButton: string;
  noUnsavedChanges: string;
  saveWarningsTitle: string;
}

export const LLM_CHANNEL_EDITOR_TEXT: Record<UiLanguage, LlmChannelEditorLocale> = {
  zh: {
    apiSurfaceOptions: [
      { value: 'chat_completions', label: 'Chat Completions（預設）' },
      { value: 'responses', label: 'Responses API' },
    ],
    invalidApiSurfaceOption: (value) => `無效配置：${value}`,
    runtimeCapabilityOptions: [
      { value: 'json', label: 'JSON', hint: '檢測 response_format JSON 輸出是否可用。' },
      { value: 'tools', label: 'Tools', hint: '檢測 function/tool calling 是否可用。' },
      { value: 'stream', label: 'Stream', hint: '檢測流式輸出是否能返回有效 chunk。' },
      { value: 'vision', label: 'Vision', hint: '檢測當前模型是否接受 image_url 輸入。' },
    ],
    capabilityStatusLabels: {
      passed: '通過',
      failed: '失敗',
      skipped: '跳過',
    },
    runtimeOnlyHermesSecretMessage: '運行時注入的 Hermes Key 不會回傳；如需在設定頁測試，請重新輸入 Key 或儲存到 .env。',
    helpDocs: [
      {
        label: 'LLM 配置指南',
        href: 'https://github.com/ZhuLinsen/daily_stock_analysis/blob/main/docs/LLM_CONFIG_GUIDE.md',
      },
      {
        label: 'LLM 服務商配置速查',
        href: 'https://github.com/ZhuLinsen/daily_stock_analysis/blob/main/docs/llm-providers.md',
      },
    ],
    modelCountConfigured: (count) => `${count} 個模型已配置`,
    modelCountEmpty: '未配置模型',
    statusConnected: '連線正常',
    statusConnectionFailed: '連線失敗',
    statusTesting: '測試中',
    missingKeyBadge: '未填 Key',
    removeChannelTooltip: '刪除管道',
    channelNameLabel: '管道名稱',
    protocolLabel: '協議',
    protocolPlaceholder: '選擇協議',
    apiSurfaceLabel: 'API Surface',
    apiSurfacePlaceholder: '選擇 API Surface',
    baseUrlLabel: 'Base URL',
    baseUrlOfficialPlaceholder: '官方介面可留空',
    configReferenceTitle: '配置參考',
    officialSourcesPrefix: '官方來源：',
    capabilityReferenceDisclaimer: '能力標籤僅用於配置參考，不代表運行時能力已驗證通過。',
    apiKeyLabel: 'API Key',
    apiKeyOllamaPlaceholder: '本地 Ollama 可留空',
    apiKeyMultiPlaceholder: '支援多個 Key 逗號分隔',
    fetchModelsLoading: '獲取中...',
    fetchModelsButton: '獲取模型',
    discoveryDefaultHint: '支援 `/models` 的 OpenAI Compatible 管道可自動拉取模型。',
    discoveredModelsLabel: '可選模型（可多選）',
    manualModelsLabelWithDiscovery: '手動模型（逗號分隔）',
    manualModelsLabelDefault: '模型（逗號分隔）',
    manualModelsHintWithDiscovery: '如有自定義模型名未出現在清單中，可繼續手動補充，儲存格式仍為逗號分隔。',
    manualModelsHintDefault: '若管道不支援自動發現或請求失敗，可直接手動填寫模型清單。',
    extraManualModelsPrefix: '額外手動模型：',
    listSeparator: '，',
    testConnectionLoading: '測試中...',
    testConnectionButton: '測試連線',
    firstModelTestNote: (model) => `基礎連線測試預設使用模型清單首項：${model}`,
    capabilitySectionTitle: '運行時能力檢測（可選）',
    capabilityHelpTitle: '運行時能力檢測',
    capabilitySectionDesc: '僅在手動觸發時發起真實 LLM 請求；多選可能需要 20-40 秒。',
    capabilityCheckLoading: '檢測中...',
    capabilityCheckButton: '檢測能力',
    currentConfigOption: (model) => `${model}（當前配置）`,
    stageLabels: {
      model_discovery: '模型發現',
      chat_completion: '聊天呼叫',
      responses: 'Responses 呼叫',
      response_parse: '回應解析',
      capability_json: 'JSON 能力',
      capability_tools: 'Tools 能力',
      capability_stream: 'Stream 能力',
      capability_vision: 'Vision 能力',
    },
    defaultStageLabel: '連線測試',
    errorLabels: {
      auth: '鑑權失敗',
      timeout: '請求逾時',
      quota: '額度或限流',
      model_not_found: '模型不可用',
      request_blocked: '請求被攔截',
      empty_response: '空回應',
      format_error: '格式異常',
      network_error: '網路異常',
      invalid_config: '配置無效',
      unsupported_protocol: '協議暫不支援',
      capability_unsupported: '能力不支援',
      skipped: '已跳過',
    },
    defaultErrorLabel: '測試失敗',
    troubleshootingHints: {
      auth: '請檢查 API Key 是否正確、是否有多餘空格，以及當前管道是否需要額外組織/專案權限。',
      timeout: '可重試；若持續逾時，請檢查 Base URL、網路代理、服務商可用區或本地防火牆。',
      quota: '請檢查餘額、套餐額度、RPM/TPM 限流或併發設定，必要時稍後重試。',
      model_not_found: '請確認模型名與管道協議匹配，並先用“獲取模型”核對該管道實際可用模型清單。',
      empty_response: '管道已連通但未返回正文；可嘗試切換相容模型、關閉額外回應模式後再測試。',
      network_error: '請檢查 Base URL、代理、TLS/證書、中轉網關或本地網路策略，並可稍後重試。',
      invalid_config: '先補齊協議、Base URL、API Key 和模型配置，再執行一鍵測試。',
      unsupported_protocol: '當前僅對 OpenAI Compatible / DeepSeek 管道提供自動模型發現，請改為手動維護模型清單。',
    },
    formatErrorDiscoveryHint: '該管道返回的 /models 回應格式不相容，請改為手動填寫模型清單。',
    formatErrorChatHint: '返回結構與預期不一致，請確認該管道相容 Chat Completions 介面。',
    emptyResponseDiscoveryHint: '該管道的 /models 介面未返回可用模型 ID；請檢查 Base URL 是否指向相容的模型清單介面，或改為手動填寫模型清單。',
    reasonHints: {
      missing_api_key: 'API Key 為空，或逗號分隔後沒有任何可用 Key；請填入至少一個有效 Key 後再測試。',
      api_key_rejected: '服務商拒絕了當前 API Key；請檢查 Key、組織/專案權限、區域和帳號狀態。',
      rate_limit: '服務商觸發 RPM/TPM 或併發限流；請降低請求頻率或稍後重試。',
      insufficient_balance: '服務商返回餘額、賬單或額度不足；請檢查帳戶餘額和套餐狀態。',
      quota_exceeded: '服務商返回配額已耗盡；請確認帳號套餐、餘量和專案額度。',
      provider_blocked: '請求被服務商或中轉網關攔截；請檢查帳號風控、地域限制、模型權限、代理商網關策略、內容安全策略或請求來源限制。',
      dns_error: '域名解析失敗；請檢查 Base URL 域名、網路代理和 DNS 配置。',
      tls_error: 'TLS/證書握手失敗；請檢查 HTTPS 證書、中轉網關或公司代理策略。',
      connection_refused: '目標服務拒絕連線；請確認 Base URL 端口、服務處理程序和防火牆配置。',
      model_access_denied: '當前帳號無法使用該模型；請確認模型是否已開通、帳號是否可見，或模型是否已被停用。',
      provider_prefix_mismatch: '模型 provider 前綴與當前管道不匹配；請確認模型名是否應使用該管道的 OpenAI-compatible 路由。',
      capability_unsupported: '當前模型或相容層不支援該能力；這不影響基礎文字連線，可換模型或關閉該能力依賴。',
    },
    testModelHintPrefix: (model) => `本次測試模型：${model}。`,
    testScopeInfo: '基礎連線測試預設只測試模型清單中的第一個模型。',
    testModelActionHint: '若該模型不可用，請調整模型順序或移除不可用模型後重試。',
    failureSummaryWithError: (prefix, summary, rawError) => `${prefix}：${summary}（原始摘要：${rawError}）`,
    failureSummary: (prefix, summary) => `${prefix}：${summary}`,
    defaultFailureSummary: '測試失敗',
    capabilitySummary: (passed, failed, skipped) => `能力檢測完成：${passed} 通過 / ${failed} 失敗 / ${skipped} 跳過`,
    validationEmptyChannelName: '管道名稱不能為空，且只能包含字母、數字或下劃線。',
    validationMixedHermesRoute: 'Mixed Hermes/non-Hermes route 暫不支援作為主生成或備選模型，請選擇純 Hermes 或純非 Hermes route。',
    validationNonCanonicalRouteAlias: '當前運行時模型使用非規範 route alias，請從下拉框重新選擇規範模型。',
    validationInvalidPrimaryModel: '當前主模型不在已啟用管道的模型清單中，請重新選擇。',
    validationInvalidAgentPrimaryModel: '當前 Agent 主模型沒有 Agent-safe 非 Hermes deployment，請重新選擇。',
    validationInvalidFallbackModel: '存在無效的備選模型，請重新選擇。',
    validationInvalidVisionModel: '當前 Vision 模型不能包含 Hermes deployment，請重新選擇純非 Hermes route。',
    saveSuccessAi: 'AI 配置已儲存',
    saveSuccessChannels: '管道配置已儲存',
    testLoadingText: '測試中...',
    testSuccessText: (resolvedModel, latencyMs) => (
      `連線成功${resolvedModel ? ` · ${resolvedModel}` : ''}${latencyMs ? ` · ${latencyMs} ms` : ''}`
    ),
    testFailureFallback: '測試失敗',
    discoveryLoadingText: '正在獲取模型清單...',
    discoverySuccessText: (count, latencyMs) => (
      `已獲取 ${count} 個模型${latencyMs ? ` · ${latencyMs} ms` : ''}`
    ),
    discoveryFailureFallback: '獲取模型失敗',
    capabilityCheckingText: '正在檢測運行時能力...',
    capabilityNoResultsText: '未返回能力檢測結果',
    capabilityFailureFallback: '能力檢測失敗',
    headerTitle: 'AI 模型配置',
    headerBadge: '管道管理',
    headerDesc: '添加服務商管道後可自動獲取模型清單並多選，也可繼續手動填寫。配置會自動同步到 .env 檔案。',
    expandLabel: '▶ 展開',
    collapseLabel: '▼ 收起',
    quickAddTitle: '快速添加管道',
    quickAddDesc: '先選擇預設服務商，再一鍵建立配置草稿。',
    channelCountBadge: (count) => `${count} 個管道`,
    addChannelButton: '+ 添加管道',
    selectProviderPlaceholder: '選擇服務商',
    channelListTitle: '管道清單',
    enabledChannelsSummary: (enabled, total) => `${enabled}/${total} 已啟用`,
    emptyChannelsTitle: '還沒有管道',
    emptyChannelsDesc: '選擇服務商預設後點擊“添加管道”即可開始配置。',
    runtimeSectionTitle: '運行時參數',
    runtimeSectionDesc: '主模型、備選模型、Vision 與 Temperature 會直接寫入運行時配置。',
    runtimeBadge: 'Runtime',
    temperatureLabel: 'Temperature',
    temperatureDesc: '控制模型輸出隨機性，0 為確定性輸出，2 為最大隨機性，推薦 0.7。',
    noAvailableModelsNotice: '先添加至少一個已啟用管道並填寫模型，下面的主模型 / 備選模型 / Vision 選項才會出現。',
    primaryModelLabel: '主模型',
    primaryModelAutoOption: '自動（使用第一個可用模型）',
    agentPrimaryModelLabel: 'Agent 主模型',
    agentPrimaryModelAutoOption: '自動（繼承普通分析主模型）',
    fallbackModelsLabel: '備選模型',
    fallbackModelsDesc: '備選模型只會在主模型失敗時使用。主模型不會重複加入備選模型。',
    visionModelLabel: 'Vision 模型',
    visionModelAutoOption: '自動（跟隨 Vision 預設邏輯）',
    yamlActiveNotice: '檢測到已配置高級模型路由 YAML：此處僅管理管道條目和基礎連線資訊。運行時主模型 / 備選模型 / Vision / Temperature 仍由下方通用欄位決定；若 YAML 解析成功，則以其中的路由與可用模型聲明為準，本配置不會覆蓋 YAML 檔案本身。',
    savingButton: '儲存中...',
    saveAiConfigButton: '儲存 AI 配置',
    saveChannelsButton: '儲存管道配置',
    noUnsavedChanges: '當前沒有未儲存的改動',
    saveWarningsTitle: '儲存後提示',
  },
  en: {
    apiSurfaceOptions: [
      { value: 'chat_completions', label: 'Chat Completions (Default)' },
      { value: 'responses', label: 'Responses API' },
    ],
    invalidApiSurfaceOption: (value) => `Invalid config: ${value}`,
    runtimeCapabilityOptions: [
      { value: 'json', label: 'JSON', hint: 'Checks whether response_format JSON output works.' },
      { value: 'tools', label: 'Tools', hint: 'Checks whether function/tool calling works.' },
      { value: 'stream', label: 'Stream', hint: 'Checks whether streaming output returns valid chunks.' },
      { value: 'vision', label: 'Vision', hint: 'Checks whether the current model accepts image_url inputs.' },
    ],
    capabilityStatusLabels: {
      passed: 'Passed',
      failed: 'Failed',
      skipped: 'Skipped',
    },
    runtimeOnlyHermesSecretMessage: 'Runtime-injected Hermes keys are not echoed back. Re-enter the key or save it to .env to test from Settings.',
    helpDocs: [
      {
        label: 'LLM Configuration Guide',
        href: 'https://github.com/ZhuLinsen/daily_stock_analysis/blob/main/docs/LLM_CONFIG_GUIDE_EN.md',
      },
      {
        label: 'LLM Provider Reference',
        href: 'https://github.com/ZhuLinsen/daily_stock_analysis/blob/main/docs/llm-providers.md',
      },
    ],
    modelCountConfigured: (count) => `${count} ${count === 1 ? 'model' : 'models'} configured`,
    modelCountEmpty: 'No models configured',
    statusConnected: 'Connected',
    statusConnectionFailed: 'Connection failed',
    statusTesting: 'Testing',
    missingKeyBadge: 'Missing Key',
    removeChannelTooltip: 'Remove channel',
    channelNameLabel: 'Channel Name',
    protocolLabel: 'Protocol',
    protocolPlaceholder: 'Select protocol',
    apiSurfaceLabel: 'API Surface',
    apiSurfacePlaceholder: 'Select API Surface',
    baseUrlLabel: 'Base URL',
    baseUrlOfficialPlaceholder: 'Leave blank for official API',
    configReferenceTitle: 'Config Reference',
    officialSourcesPrefix: 'Official Sources: ',
    capabilityReferenceDisclaimer: 'Capability badges are for configuration reference only and do not guarantee runtime support.',
    apiKeyLabel: 'API Key',
    apiKeyOllamaPlaceholder: 'Leave blank for local Ollama',
    apiKeyMultiPlaceholder: 'Comma-separated for multiple keys',
    fetchModelsLoading: 'Fetching...',
    fetchModelsButton: 'Fetch Models',
    discoveryDefaultHint: 'OpenAI-compatible channels supporting `/models` can auto-fetch available models.',
    discoveredModelsLabel: 'Available Models (Multi-select)',
    manualModelsLabelWithDiscovery: 'Manual Models (comma-separated)',
    manualModelsLabelDefault: 'Models (comma-separated)',
    manualModelsHintWithDiscovery: 'Add any custom model IDs missing from the discovered list; values are saved as a comma-separated string.',
    manualModelsHintDefault: 'Enter model IDs manually if auto-discovery is unsupported or fails.',
    extraManualModelsPrefix: 'Additional manual models: ',
    listSeparator: ', ',
    testConnectionLoading: 'Testing...',
    testConnectionButton: 'Test Connection',
    firstModelTestNote: (model) => `Basic connectivity test uses the first model in the list: ${model}`,
    capabilitySectionTitle: 'Runtime Capability Checks (Optional)',
    capabilityHelpTitle: 'Runtime Capability Checks',
    capabilitySectionDesc: 'Sends live LLM requests only when triggered manually; multi-select checks may take 20-40s.',
    capabilityCheckLoading: 'Checking...',
    capabilityCheckButton: 'Check Capabilities',
    currentConfigOption: (model) => `${model} (current)`,
    stageLabels: {
      model_discovery: 'Model Discovery',
      chat_completion: 'Chat Completion',
      responses: 'Responses Call',
      response_parse: 'Response Parsing',
      capability_json: 'JSON Capability',
      capability_tools: 'Tools Capability',
      capability_stream: 'Stream Capability',
      capability_vision: 'Vision Capability',
    },
    defaultStageLabel: 'Connection Test',
    errorLabels: {
      auth: 'Authentication Failed',
      timeout: 'Request Timeout',
      quota: 'Quota or Rate Limit',
      model_not_found: 'Model Unavailable',
      request_blocked: 'Request Blocked',
      empty_response: 'Empty Response',
      format_error: 'Format Error',
      network_error: 'Network Error',
      invalid_config: 'Invalid Config',
      unsupported_protocol: 'Protocol Not Supported',
      capability_unsupported: 'Capability Unsupported',
      skipped: 'Skipped',
    },
    defaultErrorLabel: 'Test Failed',
    troubleshootingHints: {
      auth: 'Check whether the API Key is valid without extra spaces, and verify organization/project permissions if required.',
      timeout: 'Try again; if timeouts persist, check Base URL, proxy settings, provider region, or firewall rules.',
      quota: 'Check account balance, plan quota, RPM/TPM rate limits, or concurrency limits and try again later.',
      model_not_found: 'Verify that the model name matches the channel protocol, and use "Fetch Models" to inspect available models.',
      empty_response: 'Connected but returned no text content; try a compatible model or disable extra response modes.',
      network_error: 'Check Base URL, proxy, TLS certificates, gateway settings, or local network policies and try again.',
      invalid_config: 'Complete protocol, Base URL, API Key, and model settings before running a connection test.',
      unsupported_protocol: 'Auto-discovery is only available for OpenAI Compatible / DeepSeek channels; maintain the model list manually instead.',
    },
    formatErrorDiscoveryHint: 'The /models response format from this channel is incompatible; enter the model list manually.',
    formatErrorChatHint: 'Unexpected response structure; verify that this channel supports Chat Completions.',
    emptyResponseDiscoveryHint: 'The /models endpoint returned no usable model IDs; check that Base URL targets a compatible models endpoint or enter models manually.',
    reasonHints: {
      missing_api_key: 'API Key is empty or contains no valid comma-separated key; enter at least one valid key before testing.',
      api_key_rejected: 'Provider rejected this API Key; check the key value, org/project permissions, region, and account status.',
      rate_limit: 'Provider triggered RPM/TPM or concurrency rate limits; reduce request frequency or retry later.',
      insufficient_balance: 'Provider reported insufficient balance, billing issue, or quota exhaustion; check your billing status.',
      quota_exceeded: 'Provider reported exhausted quota; check your plan limits, credits, and project quota.',
      provider_blocked: 'Request was blocked by the provider or gateway; check risk controls, geo restrictions, model permissions, content policy, or origin rules.',
      dns_error: 'DNS resolution failed; check the Base URL hostname, proxy, and DNS configuration.',
      tls_error: 'TLS/certificate handshake failed; check HTTPS certificates, relay gateway, or corporate proxy rules.',
      connection_refused: 'Target service refused connection; check the Base URL port, service process, and firewall.',
      model_access_denied: 'This account does not have access to the model; confirm the model is enabled and not restricted.',
      provider_prefix_mismatch: 'Model provider prefix does not match this channel; confirm whether it should use OpenAI-compatible routing.',
      capability_unsupported: 'The selected model or compatibility layer does not support this capability; basic text calls still work, or you can switch models.',
    },
    testModelHintPrefix: (model) => `Tested model: ${model}.`,
    testScopeInfo: 'Basic connectivity tests only check the first model in the list.',
    testModelActionHint: 'If this model is unavailable, reorder or remove it and retry.',
    failureSummaryWithError: (prefix, summary, rawError) => `${prefix}: ${summary} (raw error: ${rawError})`,
    failureSummary: (prefix, summary) => `${prefix}: ${summary}`,
    defaultFailureSummary: 'Test failed',
    capabilitySummary: (passed, failed, skipped) => `Capability checks complete: ${passed} passed / ${failed} failed / ${skipped} skipped`,
    validationEmptyChannelName: 'Channel name cannot be empty and may only contain lowercase letters, numbers, or underscores.',
    validationMixedHermesRoute: 'Mixed Hermes/non-Hermes routes are not supported as primary or fallback models; select a pure Hermes or non-Hermes route.',
    validationNonCanonicalRouteAlias: 'A runtime model uses a non-canonical route alias; reselect a canonical model from the dropdown.',
    validationInvalidPrimaryModel: 'The primary model is not in any enabled channel model list; please reselect.',
    validationInvalidAgentPrimaryModel: 'The Agent primary model has no Agent-safe non-Hermes deployment; please reselect.',
    validationInvalidFallbackModel: 'One or more fallback models are invalid; please reselect.',
    validationInvalidVisionModel: 'The Vision model cannot use a Hermes deployment; please select a non-Hermes route.',
    saveSuccessAi: 'AI configuration saved',
    saveSuccessChannels: 'Channel configuration saved',
    testLoadingText: 'Testing...',
    testSuccessText: (resolvedModel, latencyMs) => (
      `Connected${resolvedModel ? ` · ${resolvedModel}` : ''}${latencyMs ? ` · ${latencyMs} ms` : ''}`
    ),
    testFailureFallback: 'Test failed',
    discoveryLoadingText: 'Fetching model list...',
    discoverySuccessText: (count, latencyMs) => (
      `Fetched ${count} ${count === 1 ? 'model' : 'models'}${latencyMs ? ` · ${latencyMs} ms` : ''}`
    ),
    discoveryFailureFallback: 'Failed to fetch models',
    capabilityCheckingText: 'Checking runtime capabilities...',
    capabilityNoResultsText: 'No capability check results returned',
    capabilityFailureFallback: 'Capability check failed',
    headerTitle: 'AI Model Configuration',
    headerBadge: 'Channel Manager',
    headerDesc: 'Add provider channels to auto-fetch and multi-select models, or enter them manually. Settings sync to your .env file.',
    expandLabel: '▶ Expand',
    collapseLabel: '▼ Collapse',
    quickAddTitle: 'Quick Add Channel',
    quickAddDesc: 'Select a preset provider to create a channel configuration draft.',
    channelCountBadge: (count) => `${count} ${count === 1 ? 'channel' : 'channels'}`,
    addChannelButton: '+ Add Channel',
    selectProviderPlaceholder: 'Select provider',
    channelListTitle: 'Channels',
    enabledChannelsSummary: (enabled, total) => `${enabled}/${total} enabled`,
    emptyChannelsTitle: 'No channels configured',
    emptyChannelsDesc: 'Select a provider preset above and click "+ Add Channel" to get started.',
    runtimeSectionTitle: 'Runtime Parameters',
    runtimeSectionDesc: 'Primary model, fallback models, Vision, and Temperature are saved directly to runtime configuration.',
    runtimeBadge: 'Runtime',
    temperatureLabel: 'Temperature',
    temperatureDesc: 'Controls model randomness (0 = deterministic, 2 = maximum randomness; 0.7 recommended).',
    noAvailableModelsNotice: 'Add at least one enabled channel with models to unlock Primary, Fallback, and Vision model options below.',
    primaryModelLabel: 'Primary Model',
    primaryModelAutoOption: 'Auto (use first available model)',
    agentPrimaryModelLabel: 'Agent Primary Model',
    agentPrimaryModelAutoOption: 'Auto (inherit primary analysis model)',
    fallbackModelsLabel: 'Fallback Models',
    fallbackModelsDesc: 'Fallback models are only used when the primary model fails. The primary model is not duplicated in fallbacks.',
    visionModelLabel: 'Vision Model',
    visionModelAutoOption: 'Auto (follow Vision default routing)',
    yamlActiveNotice: 'Advanced model routing YAML detected: this panel only manages channel entries and connectivity. Runtime primary, fallback, Vision models, and Temperature remain controlled by the general fields below (or by parsed YAML routes, without overwriting your YAML file).',
    savingButton: 'Saving...',
    saveAiConfigButton: 'Save AI Config',
    saveChannelsButton: 'Save Channel Config',
    noUnsavedChanges: 'No unsaved changes',
    saveWarningsTitle: 'Post-save Notices',
  },
};
