/**
 * 全局：回到顶部、搜索联想、图片渐入
 */
(function () {
  function backToTop() {
    var btn = document.getElementById("epc-back-top");
    if (!btn) return;
    function tick() {
      btn.classList.toggle("is-visible", window.scrollY > window.innerHeight * 0.55);
    }
    window.addEventListener("scroll", tick, { passive: true });
    tick();
    btn.addEventListener("click", function () {
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  }

  function searchSuggest() {
    document.querySelectorAll(".js-search-suggest").forEach(function (inp) {
      var url = inp.getAttribute("data-suggest-url") || "/api/v1/search/suggest";
      var wrap = inp.closest(".search-suggest-wrap");
      var list = wrap ? wrap.querySelector(".search-suggest-list") : null;
      if (!list) return;
      var timer;
      inp.addEventListener("input", function () {
        clearTimeout(timer);
        var q = inp.value.trim();
        if (q.length < 1) {
          list.hidden = true;
          list.innerHTML = "";
          return;
        }
        timer = setTimeout(function () {
          fetch(url + "?q=" + encodeURIComponent(q))
            .then(function (r) {
              return r.json();
            })
            .then(function (d) {
              list.innerHTML = "";
              (d.items || []).forEach(function (s) {
                var li = document.createElement("li");
                var a = document.createElement("a");
                a.href = "/search?keyword=" + encodeURIComponent(s);
                a.textContent = s;
                li.appendChild(a);
                list.appendChild(li);
              });
              list.hidden = !list.children.length;
            })
            .catch(function () {
              list.hidden = true;
            });
        }, 200);
      });
      inp.addEventListener("blur", function () {
        setTimeout(function () {
          list.hidden = true;
        }, 160);
      });
    });
  }

  function lazyFade() {
    document.querySelectorAll('img[loading="lazy"]').forEach(function (img) {
      function done() {
        img.classList.add("is-loaded");
      }
      if (img.complete) done();
      else img.addEventListener("load", done);
    });
  }

  function copyPageLinks() {
    document.querySelectorAll(".js-copy-link").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var u = btn.getAttribute("data-url") || window.location.href;
        function ok() {
          var t = btn.textContent;
          btn.textContent = "已复制";
          setTimeout(function () {
            btn.textContent = t;
          }, 1800);
        }
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(u).then(ok).catch(function () {});
        }
      });
    });
  }

  var pageReadyDone = false;
  function markPageReady() {
    if (pageReadyDone) return;
    pageReadyDone = true;
    document.body.classList.add("is-page-ready");
  }

  document.addEventListener("DOMContentLoaded", function () {
    backToTop();
    searchSuggest();
    lazyFade();
    copyPageLinks();
  });

  if (document.readyState === "complete") {
    markPageReady();
  } else {
    window.addEventListener("load", markPageReady);
    window.setTimeout(markPageReady, 8000);
  }
})();
