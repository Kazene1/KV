// Chirpy's date helper reads the first two letters of <html lang>.
// Alias the selected regional locale so both zh-CN and zh-TW work with it.
(() => {
  const region = document.documentElement.lang.toLowerCase();
  const locale = dayjs.Ls[region];
  if (locale) dayjs.locale({ ...locale, name: 'zh' }, null, true);
})();
