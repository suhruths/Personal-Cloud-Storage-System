document.querySelectorAll('[data-open]').forEach(button => button.addEventListener('click', () => {
  document.getElementById(button.dataset.open)?.classList.add('visible');
}));
document.querySelectorAll('[data-close]').forEach(button => button.addEventListener('click', () => {
  button.closest('.modal-backdrop')?.classList.remove('visible');
}));
document.querySelectorAll('.modal-backdrop').forEach(backdrop => backdrop.addEventListener('click', event => {
  if (event.target === backdrop) backdrop.classList.remove('visible');
}));
document.querySelectorAll('[data-share]').forEach(button => button.addEventListener('click', () => {
  document.getElementById('share-title').textContent = `Share “${button.dataset.name}”`;
  document.getElementById('share-form').action = `/files/${button.dataset.share}/share`;
  document.getElementById('share-dialog').classList.add('visible');
}));
document.querySelectorAll('[data-confirm]').forEach(form => form.addEventListener('submit', event => {
  if (!window.confirm(form.dataset.confirm)) event.preventDefault();
}));
document.querySelectorAll('.dropzone input[type=file]').forEach(input => input.addEventListener('change', () => {
  if (input.files.length) input.closest('.dropzone').querySelector('b').textContent = input.files[0].name;
}));
