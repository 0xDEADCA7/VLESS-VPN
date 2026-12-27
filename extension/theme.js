// Тема окна. Хранится в localStorage, а не в chrome.storage: его можно прочитать
// сразу, и окно не мигает другим цветом. Пусто: как в системе.
document.documentElement.dataset.theme = localStorage.theme ?? "";
