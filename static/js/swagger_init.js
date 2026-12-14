/**
 * Self-hosted Swagger UI initializer (zero inline script, strict CSP compliant).
 */
(function () {
  "use strict";

  function getCookie(name) {
    const cookies = document.cookie ? document.cookie.split(";") : [];
    for (let i = 0; i < cookies.length; i += 1) {
      const part = cookies[i].trim();
      if (part.startsWith(name + "=")) {
        return decodeURIComponent(part.substring(name.length + 1));
      }
    }
    return "";
  }

  document.addEventListener("DOMContentLoaded", function () {
    const root = document.getElementById("fw-swagger-ui");
    if (!root || typeof window.SwaggerUIBundle !== "function") {
      return;
    }
    const schemaUrl = root.getAttribute("data-schema-url") || "/api/schema/";
    window.SwaggerUIBundle({
      url: schemaUrl,
      dom_id: "#fw-swagger-ui",
      deepLinking: true,
      requestInterceptor: function (req) {
        const csrfToken = getCookie("csrftoken");
        if (csrfToken && req.method && req.method.toUpperCase() !== "GET") {
          req.headers = req.headers || {};
          req.headers["X-CSRFToken"] = csrfToken;
        }
        return req;
      },
    });
  });
})();
