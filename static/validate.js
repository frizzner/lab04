document.querySelectorAll("form[data-book]").forEach((form) => {
  form.addEventListener("submit", (event) => {
    const title = form.elements.title;
    title.setCustomValidity(title.value.trim() ? "" : "Вкажіть назву книги.");
    if (!form.reportValidity()) {
      event.preventDefault();
      form.querySelector(".form-error").textContent = "Перевірте виділене поле.";
    }
  });
});
document.querySelectorAll("form[data-confirm]").forEach((form) => {
  form.addEventListener("submit", (event) => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  });
});
