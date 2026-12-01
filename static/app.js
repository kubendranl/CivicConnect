(() => {
  const key = "civicconnect-theme";
  const apply = (theme) => document.documentElement.dataset.theme = theme;
  apply(localStorage.getItem(key) || "light");
  document.addEventListener("DOMContentLoaded", () => {
    const toggle = document.getElementById("themeToggle");
    if (toggle) toggle.addEventListener("click", () => {
      const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      localStorage.setItem(key, next); apply(next);
    });
    document.querySelectorAll('input[type="file"]').forEach(input => {
      input.addEventListener("change", () => {
        const file = input.files && input.files[0];
        if (file && file.size > 5 * 1024 * 1024) {
          alert("Please choose an image smaller than 5 MB.");
          input.value = "";
        }
      });
    });
  });
})();
