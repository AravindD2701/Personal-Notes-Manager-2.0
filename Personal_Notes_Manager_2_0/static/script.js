const themeToggle = document.getElementById("themeToggle");

function applyTheme() {
    const dark = localStorage.getItem("notes-dark-mode") === "true";
    document.body.classList.toggle("dark-mode", dark);
    if (themeToggle) {
        themeToggle.textContent = dark ? "☀️ Light mode" : "🌙 Dark mode";
    }
}

applyTheme();

if (themeToggle) {
    themeToggle.addEventListener("click", () => {
        const dark = !document.body.classList.contains("dark-mode");
        localStorage.setItem("notes-dark-mode", String(dark));
        applyTheme();
    });
}
