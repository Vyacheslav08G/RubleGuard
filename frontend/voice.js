// Keep microphone access tied to an explicit click. Only the user submits the draft.
window.RubleGuardVoice = (() => {
  let active = null;
  const tr = (ru, en) => document.documentElement.lang.startsWith('en') ? en : ru;

  function pointAtSystemDictation(input) {
    input.focus();
    const platform = navigator.userAgentData?.platform || navigator.platform || '';
    if (/iPad|iPhone|Android/i.test(navigator.userAgent) ||
        (platform === 'MacIntel' && navigator.maxTouchPoints > 1)) {
      return tr('Нажмите микрофон на экранной клавиатуре.', 'Tap the microphone on your keyboard.');
    }
    if (/Mac/i.test(platform)) {
      return tr('В меню «Правка» выберите «Начать диктовку». Включить её можно в системных настройках клавиатуры.',
                'Choose Edit → Start Dictation. You can enable Dictation in Keyboard settings.');
    }
    if (/Win/i.test(platform)) return tr('Нажмите Win + H и говорите.', 'Press Win + H and speak.');
    return tr('Включите диктовку вашей клавиатуры. В облачной вкладке используйте блокнот на своём устройстве.',
              'Start keyboard dictation. In a cloud tab, use the notepad on your own device.');
  }

  function failure(code) {
    const errors = {
      'not-allowed': ['Разрешите микрофон для сайта в браузере и для браузера в настройках устройства, затем повторите.', 'Allow the microphone for this site and for the browser in device settings, then retry.'],
      'service-not-allowed': ['Браузер отключил службу распознавания. Используйте системную диктовку.', 'The browser disabled its speech service. Use system dictation.'],
      'audio-capture': ['Браузер не получил звук. Проверьте выбранный вход. Для облачной вкладки откройте блокнот на своём устройстве.', 'No microphone audio reached the browser. Check the input device. For a cloud tab, open the notepad on your device.'],
      'network': ['Нет связи со службой распознавания браузера. Повторите или используйте системную диктовку.', 'The browser speech service is unreachable. Retry or use system dictation.'],
      'no-speech': ['Речь не слышна. Нажмите «Диктовать» и произнесите фразу ещё раз.', 'No speech was heard. Select Dictate and say the phrase again.'],
      'language-not-supported': ['Служба браузера не поддерживает выбранный язык. Используйте системную диктовку.', 'The browser speech service does not support this language. Use system dictation.'],
      'aborted': ['Диктовка прервана. Можно начать снова.', 'Dictation was interrupted. You can retry.']
    };
    return tr(...(errors[code] || ['Не удалось начать распознавание. Повторите или используйте системную диктовку.', 'Speech recognition failed. Retry or use system dictation.']));
  }

  function appendTranscript(input, transcript) {
    const words = transcript.trim();
    if (!words) return false;
    const start = input.selectionStart;
    const end = input.selectionEnd;
    const left = input.value.slice(0, start);
    const right = input.value.slice(end);
    const prefix = left && !/\s$/.test(left) && !/^[.,!?;:]/.test(words) ? ' ' : '';
    const suffix = right && !/^[\s.,!?;:]/.test(right) ? ' ' : '';
    input.setRangeText(prefix + words + suffix, start, end, 'end');
    input.dispatchEvent(new Event('input', {bubbles: true}));
    return true;
  }

  function attach(input, host, {buttonClass = 'secondary', localPad = false} = {}) {
    const create = (tag, text) => {
      const node = document.createElement(tag);
      if (text) node.textContent = text;
      return node;
    };
    const button = create('button', tr('Диктовать', 'Dictate'));
    button.type = 'button';
    button.className = buttonClass;
    button.setAttribute('aria-pressed', 'false');
    const status = create('p');
    status.setAttribute('role', 'status');
    status.className = 'voice-status';
    const options = create('details');
    options.append(create('summary', tr('Другой способ диктовки', 'Other dictation options')));
    const system = create('button', tr('Системная диктовка', 'System dictation'));
    system.type = 'button';
    system.className = buttonClass;
    options.append(system);
    if (!localPad) {
      const note = create('p', tr('Если вы смотрите сайт через облачный браузер, откройте блокнот на своём устройстве, надиктуйте текст и скопируйте его в сделку.', 'In a cloud browser, open the notepad on your own device, dictate and copy the text into the deal.'));
      const link = create('a', tr('Скачать голосовой блокнот', 'Download voice notepad'));
      link.href = '/voice-pad.html';
      link.download = 'RubleGuard-voice.html';
      options.append(note, link);
    }
    const privacy = create('small', tr('Речь может обрабатывать служба браузера. Перед отправкой можно исправить текст.', 'The browser’s speech service may process audio. Review the text before sending.'));
    host.append(button, privacy, status, options);

    let session = null;
    let stopTimer;
    function release() {
      clearTimeout(stopTimer);
      const previous = session;
      session = null;
      if (active === cancel) active = null;
      button.disabled = false;
      button.setAttribute('aria-pressed', 'false');
      button.textContent = tr('Диктовать', 'Dictate');
      return previous;
    }
    function cancel() {
      const previous = release();
      if (previous) {
        status.textContent = tr('Диктовка остановлена.', 'Dictation stopped.');
        try { previous.abort(); } catch { /* The browser may already have stopped. */ }
      }
    }
    function report(message) {
      status.textContent = message;
      options.open = true;
    }
    system.onclick = () => {
      cancel();
      status.textContent = pointAtSystemDictation(input);
    };
    button.onclick = () => {
      if (session) {
        const stopping = session;
        button.disabled = true;
        status.textContent = tr('Завершаю диктовку…', 'Finishing dictation…');
        stopTimer = setTimeout(() => {
          if (session === stopping) {
            cancel();
            report(tr('Служба не завершила распознавание. Можно повторить.', 'The service did not finish. You can retry.'));
          }
        }, 5000);
        try { stopping.stop(); } catch { cancel(); report(failure('aborted')); }
        return;
      }
      if (active) active();
      if (!window.isSecureContext) {
        report(tr('Для микрофона откройте сайт по HTTPS или на localhost. Также доступна системная диктовка.', 'Open the site over HTTPS or localhost for microphone access, or use system dictation.'));
        return;
      }
      const policy = document.permissionsPolicy || document.featurePolicy;
      if (policy?.allowsFeature && !policy.allowsFeature('microphone')) {
        report(tr('Во встроенной вкладке доступ к микрофону запрещён. Откройте сайт в отдельном окне на своём устройстве или используйте системную диктовку.', 'This view blocks microphone access. Open the site on your device or use system dictation.'));
        return;
      }
      const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!Speech) {
        report(tr('В этом браузере нет встроенного распознавания речи. Доступна системная диктовка.', 'This browser has no built-in speech recognition. Use system dictation.'));
        return;
      }
      try {
        const rec = new Speech();
        session = rec;
        active = cancel;
        rec.lang = document.documentElement.lang.startsWith('en') ? 'en-US' : 'ru-RU';
        rec.interimResults = true;
        rec.continuous = true;
        let nextFinal = 0;
        let inserted = false;
        rec.onstart = () => {
          if (session === rec && !button.disabled) status.textContent = tr('Слушаю. Продиктуйте условия сделки.', 'Listening. Dictate the deal terms.');
        };
        rec.onresult = event => {
          if (session !== rec) return;
          let interim = '';
          for (let i = Math.max(nextFinal, event.resultIndex); i < event.results.length; i++) {
            const result = event.results[i];
            const text = result[0]?.transcript || '';
            if (result.isFinal) {
              inserted = appendTranscript(input, text) || inserted;
              nextFinal = i + 1;
            } else interim += ' ' + text;
          }
          status.textContent = interim.trim() || tr('Слушаю…', 'Listening…');
        };
        rec.onerror = event => {
          if (session !== rec) return;
          cancel();
          report(failure(event.error));
        };
        rec.onend = () => {
          if (session !== rec) return;
          release();
          if (inserted) status.textContent = tr('Текст добавлен. Проверьте сумму и срок.', 'Text added. Check the amount and deadline.');
          else report(failure('no-speech'));
        };
        button.setAttribute('aria-pressed', 'true');
        button.textContent = tr('Остановить', 'Stop');
        status.textContent = tr('Ожидаю микрофон. Если браузер спросит, разрешите доступ.', 'Waiting for the microphone. Allow access if the browser asks.');
        rec.start();
      } catch (error) {
        cancel();
        report(failure(error.name === 'NotAllowedError' ? 'not-allowed' : error.name));
      }
    };
    // Both the persistent lab dialog and the dynamically rendered interview use this control.
    const dialog = input.closest('dialog');
    dialog?.addEventListener('close', cancel);
    return () => {
      cancel();
      dialog?.removeEventListener('close', cancel);
    };
  }
  window.addEventListener('pagehide', () => active?.());
  document.addEventListener('visibilitychange', () => { if (document.hidden) active?.(); });
  return {attach};
})();
