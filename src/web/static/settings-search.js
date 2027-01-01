// Settings search: lexical BM25 over accent-free tokens with typo tolerance, plus the small search box that
// drives it. The scoring and the DOM walker are pure (no globals) so Node tests can run them; mount() is the
// only part that needs a browser.
(function () {
  "use strict";

  // ---- normalisation -------------------------------------------------------------------------------

  const MARKS = /\p{M}+/gu;
  const WORD = /[\p{L}\p{N}]+/gu;
  const STOPWORDS = new Set(["the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "is", "de", "del", "la", "el", "los", "las", "en", "y", "o", "un", "una", "para", "por", "con", "que"]);

  function fold(text) {
    return String(text ?? "").normalize("NFD").replace(MARKS, "").toLowerCase();
  }

  function tokenize(text) {
    return fold(text).match(WORD) ?? [];
  }

  // A light, symmetric stemmer for English and Spanish plurals and common endings. Both the documents and the
  // query go through it, so it only has to be consistent, not linguistically correct.
  function stem(token) {
    if (token.length <= 3) return token;
    let s = token;
    if (s.length > 4 && s.endsWith("ies")) s = `${s.slice(0, -3)}y`;
    else if (s.length > 4 && s.endsWith("es")) s = s.slice(0, -2);
    else if (s.length > 3 && s.endsWith("s") && !/(ss|us|is)$/.test(s)) s = s.slice(0, -1);
    if (s.length > 5 && s.endsWith("ing")) s = s.slice(0, -3);
    else if (s.length > 4 && s.endsWith("ed")) s = s.slice(0, -2);
    if (s.length > 4 && /[eao]$/.test(s)) s = s.slice(0, -1);
    return s;
  }

  // ---- typo tolerance ------------------------------------------------------------------------------

  // Damerau-Levenshtein (optimal string alignment); gives up above `limit` and returns limit + 1.
  function editDistance(a, b, limit) {
    if (a === b) return 0;
    if (Math.abs(a.length - b.length) > limit) return limit + 1;
    let prev2 = null;
    let prev = Array.from({ length: b.length + 1 }, (_, j) => j);
    for (let i = 1; i <= a.length; i += 1) {
      const row = [i];
      let best = i;
      for (let j = 1; j <= b.length; j += 1) {
        const cost = a[i - 1] === b[j - 1] ? 0 : 1;
        let value = Math.min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + cost);
        if (prev2 && i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) value = Math.min(value, prev2[j - 2] + 1);
        row.push(value);
        if (value < best) best = value;
      }
      if (best > limit) return limit + 1;
      prev2 = prev;
      prev = row;
    }
    return prev[b.length];
  }

  function trigrams(token) {
    const padded = `  ${token} `;
    const set = new Set();
    for (let i = 0; i + 3 <= padded.length; i += 1) set.add(padded.slice(i, i + 3));
    return set;
  }

  function trigramSimilarity(a, b) {
    const left = trigrams(a);
    const right = trigrams(b);
    let shared = 0;
    for (const gram of left) if (right.has(gram)) shared += 1;
    return (2 * shared) / (left.size + right.size);
  }

  // How well a query token matches a vocabulary term: 1 exact, 0.8 prefix, below 0.5 fuzzy, 0 none.
  // `allowPrefix` is for the token being typed (and any token of 3+ characters).
  function matchQuality(q, sq, term, termStem, allowPrefix) {
    if (term === q || termStem === sq) return { quality: 1, fuzzy: false };
    if (allowPrefix && q.length >= 2 && (term.startsWith(q) || (sq.length >= 2 && termStem.startsWith(sq)))) return { quality: 0.8, fuzzy: false };
    if (q.length < 3) return { quality: 0, fuzzy: false };
    const limit = q.length <= 5 ? 1 : 2;
    if (q.length > 4 || q[0] === term[0]) {   // a short word rarely has a typo in its first letter
      const d = Math.min(editDistance(q, term, limit), editDistance(sq, termStem, limit));
      if (d <= limit) return { quality: d === 1 ? 0.5 : 0.4, fuzzy: true };
    }
    if (allowPrefix && q.length >= 4 && term.length > q.length && editDistance(q, term.slice(0, q.length), 1) <= 1) return { quality: 0.35, fuzzy: true };
    if (q.length >= 6 && Math.abs(q.length - term.length) <= 3 && trigramSimilarity(q, term) >= 0.6) return { quality: 0.3, fuzzy: true };
    return { quality: 0, fuzzy: false };
  }

  // ---- index and ranking ---------------------------------------------------------------------------

  const WEIGHTS = { label: 3, keywords: 2.2, where: 1.5, hint: 1, id: 0.4 };
  const K1 = 1.2;
  const B = 0.75;
// A group entry edges out a single setting with the same hit; a tab is only a way to reach settings.
const KIND_FACTOR = { field: 1, group: 1.25, tab: 0.7 };

  function buildIndex(docs) {
    const vocab = new Map();
    let total = 0;
    const lengths = docs.map((doc, position) => {
      const weighted = new Map();
      let length = 0;
      const fields = {
        label: doc.label, keywords: doc.keywords, where: `${doc.group ?? ""} ${doc.tab ?? ""}`, hint: doc.hint, id: doc.key,
      };
      for (const [field, text] of Object.entries(fields)) {
        for (const token of tokenize(text)) {
          weighted.set(token, (weighted.get(token) ?? 0) + WEIGHTS[field]);
          length += WEIGHTS[field];
        }
      }
      for (const [term, tf] of weighted) {
        let entry = vocab.get(term);
        if (!entry) {
          entry = { term, stem: stem(term), postings: new Map() };
          vocab.set(term, entry);
        }
        entry.postings.set(position, tf);
      }
      total += length;
      return length;
    });
    return { docs, vocab: [...vocab.values()], lengths, average: docs.length ? total / docs.length : 1 };
  }

  function queryTokens(query) {
    const tokens = tokenize(query);
    const kept = tokens.filter((token) => !STOPWORDS.has(token));
    return kept.length ? kept : tokens;
  }

  // Ranked [{ doc, score, exact }]: documents matching more query tokens exactly or by prefix come first, then
  // the number of query words found, then BM25 score; a fuzzy match can add to a score but never lifts a document above one that matches more tokens
  // without typos.
  function search(index, query, options = {}) {
    const limit = options.limit ?? 8;
    const tokens = queryTokens(query);
    if (!tokens.length || !index.docs.length) return [];
    const count = index.docs.length;
    const found = new Map();
    tokens.forEach((q, position) => {
      const sq = stem(q);
      const allowPrefix = position === tokens.length - 1 || q.length >= 3;
      const best = new Map();
      for (const entry of index.vocab) {
        const { quality, fuzzy } = matchQuality(q, sq, entry.term, entry.stem, allowPrefix);
        if (!quality) continue;
        const df = entry.postings.size;
        const idf = Math.log(1 + (count - df + 0.5) / (df + 0.5));
        for (const [doc, tf] of entry.postings) {
          const norm = tf * (K1 + 1) / (tf + K1 * (1 - B + B * index.lengths[doc] / index.average));
          const value = quality * idf * norm;
          if (!best.has(doc) || value > best.get(doc).value) best.set(doc, { value, fuzzy });
        }
      }
      for (const [doc, hit] of best) {
        const row = found.get(doc) ?? { score: 0, exact: 0, matched: 0 };
        row.score += hit.value;
        row.matched += 1;
        if (!hit.fuzzy) row.exact += 1;
        found.set(doc, row);
      }
    });
    return [...found]
      .map(([doc, row]) => ({ doc: index.docs[doc], score: row.score * KIND_FACTOR[index.docs[doc].kind ?? "field"], exact: row.exact, matched: row.matched }))
      .sort((a, b) => b.exact - a.exact || b.matched - a.matched || b.score - a.score || String(a.doc.label).localeCompare(String(b.doc.label)))
      .slice(0, limit);
  }

  // Splits `text` into [{ text, hit }] so the words that matched the query can be marked.
  function highlight(text, query) {
    const tokens = queryTokens(query);
    const source = String(text ?? "");
    const parts = [];
    let cursor = 0;
    for (const match of source.matchAll(WORD)) {
      const word = fold(match[0]);
      const hit = tokens.some((q, position) => matchQuality(q, stem(q), word, stem(word), position === tokens.length - 1 || q.length >= 3).quality > 0);
      if (!hit) continue;
      if (match.index > cursor) parts.push({ text: source.slice(cursor, match.index), hit: false });
      parts.push({ text: match[0], hit: true });
      cursor = match.index + match[0].length;
    }
    if (cursor < source.length) parts.push({ text: source.slice(cursor), hit: false });
    return parts;
  }

  // ---- keywords ------------------------------------------------------------------------------------
  // Extra search terms (English and Spanish) per input id, data-group or tab button id. Accents do not matter.

  const KEYWORDS = {
    // settings tabs and groups
    "settings-tab-general": "preferences appearance look language ajustes preferencias apariencia idioma generales",
    "settings-tab-models": "llm ai provider profile engine modelos perfil proveedor inteligencia artificial motor",
    "settings-tab-chats": "conversations memory approvals disposable conversaciones memoria aprobaciones desechables temporales",
    "settings-tab-telegram": "bot messaging router mensajeria enrutador mensajes",
    "settings-tab-connections": "mcp integrations services accounts connectors cuentas servicios integraciones conectores",
    "settings-tab-providers": "api key login subscription claude chatgpt openrouter clave suscripcion proveedores credenciales",
    "settings-tab-users": "admin administrator accounts people passwords cuentas usuarios administracion contrasenas personas",
    "group:general-appearance": "theme dark light colour color accent look display tema oscuro claro apariencia aspecto",
    "group:general-pasting": "paste long text file attachment attach pegar texto largo archivo adjunto adjuntar",
    "group:general-language": "locale translation idioma lengua traduccion espanol ingles spanish english",
    "group:general-defaults": "default agent predeterminado por defecto agente inicial",
    "group:chats-memory": "associative recall remember fragments palace memoria asociativa recuerdos recordar",
    "group:chats-retention": "disposable temporary delete cleanup retention days desechables temporales borrar limpieza retencion dias",
    "group:chats-approvals": "permissions confirm terminal commands approve ask permisos confirmar comandos aprobar preguntar",
    "group:chats-reviewer": "smart review automatic approve ai judge revisor inteligente automatico aprobar juez",
    "group:telegram-routing": "router orchestrator choose agent bot enrutador orquestador elegir agente",
    "group:connections-services": "mcp oauth account login connect cuenta conectar servicios integraciones",
    "group:providers-openrouter-key": "api key token billing credits clave credito saldo pago",
    "group:providers-claude-login": "anthropic subscription login oauth suscripcion sesion iniciar",
    "group:providers-chatgpt-login": "openai subscription login oauth plus pro suscripcion sesion iniciar",
    "group:users-add": "create new account invite user crear nuevo cuenta invitar usuario alta",
    // general
    "settings-thinking": "reasoning thoughts chain show hide display razonamiento pensamiento ver mostrar ocultar",
    "settings-agent-avatar": "picture photo image profile icon avatar imagen foto perfil icono respuestas",
    "settings-auto-fold": "collapse tool steps reasoning block fold close plegar colapsar pasos herramientas bloque cerrar",
    "settings-paste-chars": "paste long text file attachment attach characters limit pegar texto largo archivo adjunto adjuntar caracteres limite",
    "settings-paste-lines": "paste long text file attachment attach lines limit pegar texto largo archivo adjunto adjuntar lineas limite",
    "settings-theme": "dark light mode night colour color appearance system oscuro claro modo noche apariencia tema sistema",
    "settings-date-order": "format day month year calendar dmy mdy formato dia mes ano calendario fechas",
    "settings-time-format": "clock hours 12h 24h am pm hora reloj formato horas",
    "settings-language": "locale translation espanol ingles spanish english idioma lengua traduccion telegram",
    "settings-default-agent": "assistant new chat initial predeterminado inicial asistente nuevo chat por defecto",
    "settings-voice-early": "voice note transcribe early record stop quota audio provider nota voz transcribir grabar cuota proveedor",
    "settings-stt-language": "speech voice audio dictation transcription microphone stt voz dictado transcripcion microfono habla idioma",
    "settings-stt-prompt": "speech voice audio transcription vocabulary context terms words names jargon prompt hints stt voz transcripcion vocabulario contexto terminos palabras nombres jerga",
    "settings-avatar-free": "transparent png border circle crop round transparente borde circulo recorte redondo",
    "accent-hue": "colour color picker custom accent hue tono color acento personalizado",
    "background-dark-hue": "dark background colour color picker custom hue presets theme fondo oscuro color personalizado tema",
    "background-light-hue": "light background colour color picker custom hue presets theme fondo claro color personalizado tema",
    "accent-hex": "colour color hex code custom accent codigo color acento personalizado",
    "background-dark-hex": "dark background colour color hex code custom theme fondo oscuro codigo color personalizado tema",
    "background-light-hex": "light background colour color hex code custom theme fondo claro codigo color personalizado tema",
    // models
    "settings-profiles-active": "profile switch active llm model perfil activo cambiar modelo",
    "settings-profiles-select": "profile edit choose model roles perfil editar elegir modelo roles",
    "settings-profile-name": "rename profile nombre perfil renombrar",
    // chats and memory
    "settings-compaction-trigger": "automatic compaction trigger percent context window summarise long chat compactacion automatica umbral porcentaje ventana contexto resumir",
    "settings-assoc-max": "associative memory matches limit fragments recall maximum memoria asociativa limite coincidencias fragmentos recuerdos maximo",
    "settings-assoc-palace": "mind palace notes slots reserved memory notas palacio mental reservados hueco memoria",
    "settings-disposable-days": "temporary chats delete retention cleanup expire days desechables temporales borrar retencion caducar dias",
    "settings-approval-mode": "ask permission terminal commands safe auto approve smart manual preguntar permiso comandos seguro automatico aprobar manual",
    "settings-approval-timeout": "expiry timeout minutes card wait approval caducidad tiempo espera minutos tarjeta aprobacion",
    "settings-reviewer-prompt": "smart reviewer instructions rules ai judge prompt revisor instrucciones reglas criterio",
    // telegram
    "settings-orchestrator": "router auto choose agent bot telegram routing enrutador automatico elegir agente",
    "settings-core-agent": "fallback unsure router default telegram agent respaldo agente por defecto dudoso enrutador",
    // providers and users
    "openrouter-key-input": "api key token credits billing clave credito saldo",
    "usage-show-openrouter": "always show usage meter dots openrouter credits siempre mostrar medidor uso",
    "usage-show-claude": "always show usage meter dots claude subscription siempre mostrar medidor uso suscripcion",
    "usage-show-chatgpt": "always show usage meter dots chatgpt subscription siempre mostrar medidor uso suscripcion",
    "openrouter-orange": "openrouter usage colours colors orange threshold credits dollars percent balance meter naranja umbral colores saldo porcentaje",
    "openrouter-red": "openrouter usage colours red threshold credits rojo umbral",
    "claude-login-code": "anthropic oauth code paste login codigo pegar sesion",
    "wizard-id": "username login identifier account usuario identificador cuenta",
    "wizard-name": "display name person nombre visible persona",
    "wizard-language": "locale idioma lengua",
    "wizard-level": "permission role admin operator maximum level permiso rol administrador operador nivel maximo",
    "wizard-password": "secret generate login contrasena clave generar acceso",
    "wizard-key": "openrouter api key token billing clave credito",
    "wizard-claude-code": "claude login folder anthropic carpeta sesion",
    "wizard-agent-id": "first agent identifier primer agente identificador",
    "wizard-agent-name": "first agent assistant primer agente asistente nombre",
    "wizard-template": "starting point preset personality plantilla punto partida personalidad",
    "wizard-model": "llm first agent model modelo primer agente",
    // agent: tabs and groups
    "agent-tab-basic": "identity model reasoning behaviour settings identidad modelo razonamiento comportamiento ajustes basicos",
    "agent-tab-tools": "terminal delegation approvals permissions herramientas delegacion aprobaciones permisos",
    "agent-tab-mcp": "servers integrations connectors external servidores integraciones conectores externos",
    "agent-tab-folders": "directories files index search documents carpetas archivos directorios indice busqueda documentos",
    "agent-tab-soul": "personality prompt memory files soul memory user personalidad memoria alma archivos",
    "agent-tab-dream": "consolidation sleep schedule nightly memory maintenance sueno consolidacion programacion nocturno mantenimiento",
    "agent-tab-sessions": "dream history log past runs sueno historial registro ejecuciones sesiones",
    "group:agent-identity": "name description personality prompt soul nombre descripcion personalidad",
    "group:agent-share": "invite collaborate access user share compartir invitar colaborar acceso usuario",
    "group:agent-avatar": "picture photo image icon profile imagen foto icono perfil",
    "group:agent-level": "permission role privilege access permiso rol privilegio acceso nivel",
    "group:agent-model": "llm engine reasoning effort thinking modelo motor razonamiento esfuerzo pensamiento",
    "group:agent-behavior": "chat streaming memory tools compaction context comportamiento memoria herramientas compactacion contexto",
    "group:agent-toolgroups": "tools capabilities enable web files terminal herramientas capacidades activar archivos",
    "group:agent-terminal": "shell command line bash execute backend machine timeout terminal comandos consola ejecutar maquina",
    "group:agent-delegation": "subagent workers parallel tasks delegate subagentes trabajadores paralelo tareas delegar",
    "group:agent-approvals": "terminal rules allow deny ask permission approval reglas permitir denegar preguntar permiso aprobacion",
    "group:agent-memory-limits": "size characters soul memory user file limit tamano caracteres limite archivo maximo",
    "group:dream-schedule": "when nightly daily hourly cron timer cuando nocturno diario cada horas programar horario",
    "group:dream-model": "llm limits tokens minutes effort modelo limites tokens minutos esfuerzo",
    "group:dream-tools": "web search folders read only tools busqueda web carpetas solo lectura herramientas",
    "group:dream-prompt": "instructions custom prompt dream instrucciones personalizado sueno",
    "group:dream-after": "telegram notify message workers read chats notificar mensaje trabajadores leer chats",
    // agent: identity
    "agent-name": "title label agent rename nombre titulo etiqueta agente renombrar",
    "agent-description": "summary about orchestrator router resumen sobre descripcion enrutador",
    "agent-hidden": "hide invisible list selector ocultar invisible lista selector oculto",
    "agent-prompt": "soul personality system prompt instructions persona personalidad instrucciones sistema alma",
    "agent-share-user": "invite collaborate access user id invitar colaborar acceso usuario",
    "agent-avatar-free": "transparent png border circle crop transparente borde circulo recorte",
    "agent-level": "permission role privilege access max level permiso rol privilegio acceso nivel",
    // agent: model and behaviour
    "agent-model": "llm engine default override chat modelo motor por defecto sustituir",
    "agent-use-task-complexity": "delegation worker profile low medium high delegación trabajador perfil baja media alta",
    "agent-effort": "thinking low medium high effort reasoning level pensamiento bajo medio alto esfuerzo razonamiento nivel",
    "agent-reasoning": "thinking chain thought think reasoning model razonamiento pensamiento cadena pensar",
    "agent-keep-reasoning": "remember thoughts history thinking memory recordar pensamientos historial razonamiento memoria",
    "agent-tokens-enabled": "thinking budget cap limit tokens reasoning presupuesto tope limite razonamiento",
    "agent-reasoning-tokens": "thinking budget cap limit max tokens presupuesto tope limite maximo",
    "agent-stream": "live typing real time partial replies tiempo real escribiendo respuestas parciales transmitir",
    "agent-memory": "remember files notes mind palace long term recordar archivos notas memoria largo plazo",
    "agent-recall-knowledge": "manual help docs built in skill self documentation ayuda documentacion habilidad manual",
    "agent-associative": "associative memory recall search fragments auto retrieval memoria asociativa recuerdo busqueda fragmentos recuperacion",
    "agent-associative-execution": "parallel sequential before after timing associative search paralelo secuencial antes despues orden busqueda",
    "agent-max-hops": "tool calls rounds iterations loops limit steps rondas llamadas herramientas iteraciones bucle limite pasos",
    "agent-compaction-enabled": "summarise summarize context window long chats shrink compact resumir contexto ventana chats largos reducir compactar",
    "agent-compaction-mode": "units percent tokens window context unidades porcentaje ventana contexto",
    "agent-compaction-trigger": "threshold when context full percent tokens umbral cuando contexto lleno porcentaje",
    "agent-compaction-keep": "recent messages verbatim tail preserve mensajes recientes literal conservar final",
    "agent-compaction-model": "summary llm small cheap summariser resumen modelo barato resumidor",
    // agent: tools
    "agent-tools": "functions capabilities enable disable actions funciones capacidades activar desactivar acciones",
    "agent-terminal-default": "shell machine host server backend run commands maquina servidor ejecutar comandos consola",
    "agent-terminal-timeout": "seconds limit kill command long running segundos limite matar comando espera",
    "agent-delegation-enabled": "subagent workers helper spawn tasks enable subagente trabajadores ayudante tareas activar delegar",
    "agent-delegation-parallel": "concurrent simultaneous workers at once concurrencia simultaneos trabajadores a la vez paralelas",
    "agent-delegation-timeout": "seconds minutes limit worker time deadline segundos minutos limite tiempo trabajador plazo",
    "agent-delegation-tokens": "budget cap limit cost input output tokens worker presupuesto tope limite coste entrada salida",
    "agent-delegation-text": "size characters length goal context field limit tamano caracteres longitud objetivo campo limite",
    "agent-delegation-model": "worker llm default model subagent trabajador modelo por defecto subagente",
    "agent-rules-default": "fallback allow deny ask approval rule no match terminal respaldo permitir denegar preguntar regla aprobacion terminal",
    // agent: soul and memory
    "soul-content": "personality prompt system soul md edit personalidad instrucciones sistema editar",
    "memory-content": "notes long term remember memory md edit notas largo plazo recordar editar",
    "user-memory-content": "about me profile facts user md edit sobre mi perfil datos editar",
    "agent-memory-soul": "personality size characters limit soul md tamano caracteres limite personalidad",
    "agent-memory-memory": "notes size characters limit memory md tamano caracteres limite notas",
    "agent-memory-user": "profile size characters limit user md tamano caracteres limite perfil",
    // agent: dream
    "dream-mode-manual": "on demand only no schedule button manual bajo demanda sin horario boton",
    "dream-mode-repeat": "repeat every interval hours days weeks weekly daily thursday weekday chips repetir cada intervalo horas dias semanas semanal diario jueves dia semana",
    "dream-repeat-n": "interval repeat periodic hours days weeks intervalo repetir periodico horas dias semanas",
    "dream-repeat-unit": "unit hours days weeks unidad horas dias semanas",
    "dream-repeat-time": "time clock night hour hora reloj noche",
    "dream-mode-activity": "after chats messages activity trigger usage count despues chats mensajes actividad disparador uso",
    "dream-activity-n": "number of chats or messages activity count numero chats mensajes actividad",
    "dream-activity-unit": "unit chats messages unidad mensajes",
    "dream-mode-cron": "cron expression weekday schedule custom expresion cron dia semana programacion",
    "dream-cron": "cron expression minute hour weekday expresion minuto hora dia semana",
    "dream-model": "llm engine dream consolidation modelo motor sueno consolidacion",
    "dream-effort": "thinking low medium high reasoning level esfuerzo razonamiento nivel bajo medio alto",
    "dream-max-tokens": "budget cap limit cost tokens presupuesto tope limite coste",
    "dream-max-minutes": "time limit duration deadline minutes tiempo limite duracion plazo minutos",
    "dream-tool-web": "internet tavily search online busqueda internet en linea",
    "dream-tool-folders": "directories read only files documents carpetas directorios solo lectura archivos documentos",
    "dream-prompt": "instructions custom text dream guide instrucciones texto personalizado guia sueno",
    "dream-notify": "notifications alerts push sound telegram message ping when finished notificaciones avisos sonido mensaje cuando termine notificar",
    "dream-delegate": "workers subagents long chats read parallel trabajadores subagentes chats largos leer paralelo",
    "dream-delegate-model": "worker llm cheap subagent model trabajador modelo barato subagente",
    // other settings controls with a generic id
  };

  // Inputs that deliberately have no entry: the label says it all, or they are not user preferences.
  const NO_KEYWORDS = new Set(["confirm-input", "model-search", "model-zdr", "model-sort", "model-tools", "model-images", "model-reasoning", "model-audio", "model-video", "model-files", "model-cache", "model-imagegen", "automation-agent", "automation-title", "automation-instruction", "automation-kind", "automation-minutes", "automation-cron", "automation-at", "automation-process"]);

  // ---- DOM walker ----------------------------------------------------------------------------------

  const FIELD_TAGS = new Set(["INPUT", "SELECT", "TEXTAREA"]);
  const SKIP_TYPES = new Set(["hidden", "file", "button", "submit", "reset", "image"]);

  function clean(text) {
    return String(text ?? "").replace(/\s+/g, " ").trim();
  }

  function attr(node, name) {
    return node.getAttribute ? node.getAttribute(name) : null;
  }

  function childrenOf(node) {
    return node.children ? [...node.children] : [];
  }

  // Walks `root` and returns one document per visible setting, group and tab. Anything with the `hidden`
  // attribute (or below such an element) is skipped, except the containers named in `options.containers`
  // (tab panels, switched by their tab) and the ids in `options.transparent` (wrappers hidden together with a
  // tab panel). options: { containers: { [id]: { title, tabKey, tabEl, available } }, transparent: [ids],
  // byId(id), keywords }.
  function collectDocuments(root, options) {
    const containers = options.containers ?? {};
    const transparent = new Set(options.transparent ?? []);
    const keywords = options.keywords ?? KEYWORDS;
    const byId = options.byId ?? (() => null);
    const labelsFor = new Map();
    const docs = [];
    const seen = new Set();

    (function scan(node) {
      if (node.tagName === "LABEL" && attr(node, "for")) labelsFor.set(attr(node, "for"), node);
      childrenOf(node).forEach(scan);
    })(root);

    function labelOf(node) {
      const id = node.id;
      const candidates = [byId(`${id}-label`), labelsFor.get(id)];
      for (const element of candidates) {
        const text = element && clean(element.textContent);
        if (text) return text;
      }
      return clean(attr(node, "aria-label") || attr(node, "title") || attr(node, "placeholder"));
    }

    function emit(doc) {
      if (!doc.label || !doc.key || seen.has(doc.key)) return;
      seen.add(doc.key);
      docs.push({ hint: "", group: "", ...doc, keywords: keywords[doc.key] ?? "" });
    }

    function walk(node, context) {
      const id = node.id ?? "";
      const container = containers[id];
      if (node.hidden && !container && !transparent.has(id)) return;
      let next = context;
      if (container) {
        if (!container.available) return;
        next = { tab: container.title, container: id, group: "" };
        if (container.tabKey) emit({ key: container.tabKey, kind: "tab", label: container.title, tab: "", container: id, id, el: container.tabEl ?? node });
      }
      if (node.tagName === "DETAILS" && (node.dataset?.group || attr(node, "data-group"))) {
        const summary = childrenOf(node).find((child) => child.tagName === "SUMMARY");
        const title = clean(summary?.textContent);
        next = { ...next, group: title };
        emit({ key: `group:${node.dataset?.group ?? attr(node, "data-group")}`, kind: "group", label: title, tab: next.tab, container: next.container, id, el: summary ?? node, details: node });
      } else if (FIELD_TAGS.has(node.tagName) && id && !SKIP_TYPES.has(String(attr(node, "type") ?? "").toLowerCase())) {
        emit({
          key: id, kind: "field", label: labelOf(node), hint: clean(byId(`${id}-hint`)?.textContent),
          group: next.group, tab: next.tab, container: next.container, id, el: node,
        });
      }
      if (node.tagName === "SELECT") return;
      for (const child of childrenOf(node)) walk(child, next);
    }
    walk(root, { tab: "", container: "", group: "" });
    return docs;
  }

  // ---- search box ----------------------------------------------------------------------------------

  const FLASH_MS = 1500;

  function isTyping(target) {
    return Boolean(target) && (["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName) || target.isContentEditable);
  }

  // options: { host, scope, labels() -> { placeholder, empty, clear, hint }, collect() -> docs, reveal(doc),
  // limit }. Returns { reset, focus }.
  function mount(options) {
    const { host } = options;
    const doc = host.ownerDocument;
    const make = (tag, className, props = {}) => Object.assign(doc.createElement(tag), { className, ...props });
    const listId = `${host.id || options.scope}-results`;
    const input = make("input", "settings-search-input", { type: "search", autocomplete: "off", spellcheck: false, enterKeyHint: "go" });
    input.setAttribute("role", "combobox");
    input.setAttribute("aria-autocomplete", "list");
    input.setAttribute("aria-expanded", "false");
    input.setAttribute("aria-controls", listId);
    const clear = make("button", "icon-btn settings-search-clear", { type: "button", textContent: "×", hidden: true });
    const list = make("ul", "settings-search-results", { id: listId, hidden: true });
    list.setAttribute("role", "listbox");
    const box = make("div", "settings-search-box");
    box.append(input, clear);
    host.classList.add("settings-search");
    host.replaceChildren(box, list);

    let index = null;
    let results = [];
    let active = -1;
    let flashTimer = null;

    function applyLabels() {
      const labels = options.labels();
      input.placeholder = labels.placeholder;
      input.setAttribute("aria-label", labels.placeholder);
      input.title = labels.hint;
      clear.title = labels.clear;
      clear.setAttribute("aria-label", labels.clear);
      return labels;
    }

    function rebuild() {
      index = buildIndex(options.collect());
    }

    function close() {
      list.hidden = true;
      input.setAttribute("aria-expanded", "false");
      input.removeAttribute("aria-activedescendant");
      active = -1;
    }

    function setActive(position) {
      active = position;
      [...list.children].forEach((item, at) => item.setAttribute("aria-selected", String(at === position)));
      const item = list.children[position];
      if (item) {
        input.setAttribute("aria-activedescendant", item.id);
        item.scrollIntoView?.({ block: "nearest" });
      } else input.removeAttribute("aria-activedescendant");
    }

    function flash(element) {
      const target = element.closest?.(".setting-row, label, .agent-file, summary, button") ?? element;
      clearTimeout(flashTimer);
      for (const old of doc.querySelectorAll(".search-flash")) old.classList.remove("search-flash");
      void target.offsetWidth;   // restart the animation when the same field is picked twice
      target.classList.add("search-flash");
      flashTimer = setTimeout(() => target.classList.remove("search-flash"), FLASH_MS);
    }

    function choose(result) {
      const target = result.doc;
      close();
      input.value = "";
      clear.hidden = true;
      results = [];
      options.reveal(target);
      let parent = target.details ?? target.el.parentElement;
      for (; parent; parent = parent.parentElement) if (parent.tagName === "DETAILS") parent.open = true;
      const settle = () => {
        target.el.scrollIntoView?.({ block: "center", behavior: "smooth" });
        target.el.focus?.({ preventScroll: true });
        flash(target.el);
      };
      (doc.defaultView?.requestAnimationFrame ?? ((fn) => setTimeout(fn, 0)))(settle);
    }

    function render() {
      const labels = options.labels();
      list.replaceChildren();
      if (!input.value.trim()) return close();
      results = search(index, input.value, { limit: options.limit ?? 8 });
      if (!results.length) {
        list.append(make("li", "settings-search-empty", { textContent: labels.empty }));
      }
      results.forEach((result, at) => {
        const item = make("li", "settings-search-item", { id: `${listId}-${at}` });
        item.setAttribute("role", "option");
        item.setAttribute("aria-selected", "false");
        const title = make("span", "settings-search-label");
        for (const part of highlight(result.doc.label, input.value)) {
          if (part.hit) title.append(make("mark", "", { textContent: part.text }));
          else title.append(doc.createTextNode(part.text));
        }
        const path = [result.doc.tab, result.doc.kind === "field" ? result.doc.group : ""].filter((part) => part && part !== result.doc.label);
        item.append(title, make("span", "settings-search-path", { textContent: path.join(" › ") }));
        item.addEventListener("mousedown", (event) => { event.preventDefault(); choose(result); });
        list.append(item);
      });
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
      setActive(results.length ? 0 : -1);
    }

    function reset() {
      input.value = "";
      clear.hidden = true;
      index = null;
      close();
    }

    input.addEventListener("focus", () => { applyLabels(); rebuild(); if (input.value.trim()) render(); });
    input.addEventListener("input", () => {
      clear.hidden = !input.value;
      if (!index) rebuild();
      render();
    });
    input.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        if (input.value || !list.hidden) { event.preventDefault(); event.stopPropagation(); input.value = ""; clear.hidden = true; close(); }
      } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        if (list.hidden && input.value.trim()) render();
        if (!results.length) return;
        event.preventDefault();
        const step = event.key === "ArrowDown" ? 1 : -1;
        setActive((active + step + results.length) % results.length);
      } else if (event.key === "Enter") {
        event.preventDefault();
        if (results[active]) choose(results[active]);
      }
    });
    input.addEventListener("blur", () => { setTimeout(() => { if (doc.activeElement !== input) close(); }, 120); });
    clear.addEventListener("click", () => { input.value = ""; clear.hidden = true; close(); input.focus(); });
    applyLabels();

    return { reset, focus: () => { input.focus(); input.select(); } , input };
  }

  const api = {
    fold, tokenize, stem, editDistance, trigramSimilarity, matchQuality, buildIndex, search, highlight, queryTokens,
    collectDocuments, mount, isTyping, KEYWORDS, NO_KEYWORDS,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else globalThis.SettingsSearch = api;
})();
