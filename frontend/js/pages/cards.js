/* 色牢度染厂台 · cards
 * 通用在机表 + 三项牢度齐套灯 + 专用封样口 + 正式对外卡只读引用。 */
(function () {
  DF.bindPage({
    active: 'cards',
    apiBase: '/api/cards',
    preferredKeys: ['id', 'card_no', 'lot_no', 'grade_no', 'status', 'note'],
    formMap: {},
  });

  function lamp(label, ok, detail) {
    const tone = ok ? 'st-ok' : 'st-bad';
    const word = ok ? '达标' : (detail || '未齐');
    return `<span class="${tone}">● ${DF.esc(label)}：${DF.esc(word)}</span>`;
  }

  async function checkTriad() {
    const lot = document.getElementById('seal-lot').value.trim();
    const lamps = document.getElementById('triad-lamps');
    const blockerBox = document.getElementById('seal-blockers');
    const formal = document.getElementById('formal-card');
    if (!lot) { DF.flash('请填写坯布批号', true); return; }
    try {
      const report = await DF.api('GET', `/api/dye/report/${encodeURIComponent(lot)}`);
      const f = report.fastness;
      const stages = {};
      report.stages.forEach((s) => { stages[s.stage] = s; });
      lamps.innerHTML = [
        lamp('皂洗', !!(f.wash && f.wash.status === '达标'), f.wash ? f.wash.status : '缺行'),
        lamp('摩擦', !!(f.rub && f.rub.status === '达标'), f.rub ? f.rub.status : '缺行'),
        lamp('日晒', !!(f.light && f.light.status === '达标'), f.light ? f.light.status : '缺行'),
      ].join('　');
      const seal = report.seal;
      blockerBox.innerHTML = seal.ok
        ? "<li><span class='st-ok'>齐套可封（同批仍只允许一张已封样）</span></li>"
        : DF.renderBlockers(seal.blockers);
      // 联读正式引用：草稿与未齐影子不会出现在这里
      const card = report.snapshot.card;
      formal.innerHTML = card
        ? `<span class="st-ok">${DF.esc(card.card_no)}（${DF.esc(card.status)}）</span>`
        : "<span class='muted'>无正式对外卡（草稿/未齐影子不引用）</span>";
    } catch (ex) {
      DF.flash(String(ex.message || ex), true);
    }
  }

  async function doSeal() {
    const id = document.getElementById('seal-card-id').value.trim();
    if (!id) { DF.flash('请填写待封色卡 ID', true); return; }
    try {
      const data = await DF.api('POST', `/api/cards/${encodeURIComponent(id)}/seal`, {});
      DF.flash(`封样成功：${data.item.card_no}`, false);
      await checkTriad();
      document.getElementById('btn-refresh')?.click();
    } catch (ex) {
      DF.flash(`封样拒回：${ex.message || ex}`, true);
      await checkTriad();
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('btn-seal-check')?.addEventListener('click', checkTriad);
    document.getElementById('btn-do-seal')?.addEventListener('click', doSeal);
  });
})();
