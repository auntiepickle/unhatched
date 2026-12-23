import Foundation

/// Runs in the page before the page's own code. It changes nothing that the page does; it tells the app two things that
/// a page of any firmware version does not tell by itself:
/// - Does the page still hear the Hatch? The page listens to an EventSource, on which the Hatch says something at least
///   every 10 seconds. A Hatch that is unplugged does not hang up, so silence has to count as "gone": the script then
///   ends the stream with an error, and the page does what it does for any error, it connects again.
/// - What does the page keep on this phone? See `KeptByPage`.
enum PageScript {
    static func source(kept: KeptByPage?, textScale: Double = 1) -> String {
        let json = kept.flatMap { try? JSONEncoder().encode($0) }.map { String(decoding: $0, as: UTF8.self) } ?? "null"
        return "(\(body))(\(json), \(textScale));"
    }

    private static let body = #"""
    (kept, scale) => {
      const app = window.webkit.messageHandlers.unhatchedApp;
      const tell = (type, more) => app.postMessage({ type, ...more });

      // Larger text on the phone makes all of the page larger. It then has to lay itself out in fewer points, or it is wider
      // than the screen and can be pushed around. The page names its own viewport when it starts; this one stands.
      const fit = () => {
        const want = `initial-scale=${scale}, minimum-scale=${scale}, maximum-scale=${scale}, user-scalable=no, viewport-fit=cover`;
        let meta = document.querySelector('meta[name="viewport"]');
        if (!meta) {
          meta = document.createElement('meta');
          meta.name = 'viewport';
          document.head.append(meta);
        }
        if (meta.content !== want) meta.content = want;
      };
      const watch = new MutationObserver(() => {
        if (!document.head) return;
        watch.disconnect();
        fit();
        watch.observe(document.head, { childList: true, subtree: true, attributes: true, attributeFilter: ['content'] });
      });
      watch.observe(document, { childList: true, subtree: true });
      window.unhatchedTextScale = to => { scale = to; if (document.head) fit(); };

      try {
        const setItem = Storage.prototype.setItem;
        if (kept && (kept.origin !== location.origin || !localStorage.length)) {
          for (const [key, value] of Object.entries(kept.items)) setItem.call(localStorage, key, value);
        }
        const report = () => tell('kept', { items: { ...localStorage } });
        Storage.prototype.setItem = function (key, value) {
          setItem.call(this, key, value);
          if (this === localStorage) report();
        };
        if (localStorage.length) report();
      } catch { /* a page without storage */ }

      const Native = window.EventSource;
      let stream = null, heardAt = 0, hearing = false, name = '', tick = Date.now();
      const heard = event => {
        if (event.target !== stream) return;
        heardAt = Date.now();
        if (!hearing) { hearing = true; tell('heard'); }
      };
      window.EventSource = class extends Native {
        constructor(...given) {
          super(...given);
          stream = this;
          heardAt = Date.now();                        // a new connection gets its own time to say something
          this.addEventListener('open', heard);
          this.addEventListener('ping', event => {
            heard(event);
            try {
              const title = JSON.parse(event.data).title;
              if (title && title !== name) { name = title; tell('name', { name }); }
            } catch { /* later pings carry no name */ }
          });
          this.addEventListener('state', event => {
            heard(event);
            if (event.data.includes('"id":"update-')) tell('updating', { now: event.data.includes('"INSTALLING"') });
          });
          this.addEventListener('error', event => {
            if (event.target !== stream) return;
            hearing = false;
            tell('lost');
          });
        }
      };
      const checkFor = silence => {
        if (stream && hearing && Date.now() - heardAt > silence) stream.dispatchEvent(new Event('error'));
      };
      setInterval(() => {
        const late = Date.now() - tick > 9000;       // the app was asleep, and so was this clock: listen first
        tick = Date.now();
        if (!late) checkFor(32000);                  // a page that looks after this itself does so at 25 seconds
      }, 5000);
      // Reports that came in while the app was asleep arrive in the first moment.
      window.unhatchedWake = () => setTimeout(checkFor, 1500, 12000);
    }
    """#
}
