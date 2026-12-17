async (page) => {
  await page.goto('http://127.0.0.1:5079');
  await page.evaluate(() => { showStep(1); switchTab(document.querySelectorAll('.tab-item')[1], 1); });
  const assert = (condition, message) => { if (!condition) throw new Error(message); };
  const options = [
    ['', false],
    ['1-与其他行业系统连接', false],
    ['2-与本行业其他单位系统连接', false],
    ['3-与本单位其他系统连接', false],
    ['9-其他', true],
  ];
  for (const [value, expected] of options) {
    await page.locator('#interconnect').selectOption(value);
    assert(await page.locator('#interconnect_other').isVisible() === expected, `互联情况“${value}”补充框显隐错误`);
  }
  await page.locator('#interconnect_other').fill('测试补充说明');
  await page.locator('#interconnect').selectOption('3-与本单位其他系统连接');
  assert(await page.locator('#interconnect_other').inputValue() === '', '切回固定互联选项应清空补充说明');
  const target = await page.evaluate(() => collectFormData().target);
  assert(target.interconnect === '3-与本单位其他系统连接' && target.interconnect_other === '', '固定互联选项不应提交补充内容');
  await page.evaluate(() => fillBeianData({target: {interconnect: '3-与本单位其他系统连接', interconnect_other: '旧补充说明'}}));
  assert(!await page.locator('#interconnect_other').isVisible() && await page.locator('#interconnect_other').inputValue() === '', '回填固定选项不能显示或保留旧补充说明');
  await page.evaluate(() => fillBeianData({target: {interconnect: '9-其他', interconnect_other: '实际补充说明'}}));
  assert(await page.locator('#interconnect_other').isVisible() && await page.locator('#interconnect_other').inputValue() === '实际补充说明', '回填其他选项应保留补充说明');
  const shared = await page.evaluate(() => {
    const groups = [
      ['biz_type', 'biz_type_other'], ['svc_scope', 'svc_scope_other'],
      ['svc_target', 'svc_target_other'], ['deploy_scope', 'deploy_scope_other'],
      ['net_type', 'net_type_other'], ['cloud_service', 'cloud_service_other'],
      ['cloud_deploy', 'cloud_deploy_other'],
    ];
    for (const [selectId, inputId] of groups) {
      const select = document.getElementById(selectId);
      const input = document.getElementById(inputId);
      for (const option of select.options) {
        select.value = option.value;
        toggleOtherInput(select, inputId);
        const expected = ['其他', '其它', '9-其他', '99-其他'].includes(option.value);
        if ((input.style.display !== 'none') !== expected) throw new Error(`${selectId}：“${option.value}”显隐错误`);
      }
    }
    return groups.length;
  });
  await page.evaluate(() => {
    const project = {project_name: '回归测试'};
    const first = {system_name: '甲系统', form_data: {
      unit: {unit_name: '测试单位'}, grading: {has_report: true, has_review: true},
      target: {name: '甲系统', run_date: '2024年6月', network_type: '9', network_type_other: '内网',
               interconnect: '9', interconnect_other: '单向交换'},
    }};
    applySystemSnapshot(project, first);
    const second = buildNewSystemPayload('回归测试', '乙系统', first);
    applySystemSnapshot(project, {system_name: '乙系统', form_data: second.formData});
    const {target, grading} = collectFormData();
    if (target.run_date || target.interconnect_other || target.network_type_other) throw new Error('新系统残留网络或日期');
    if (grading.report_name !== '测试单位-乙系统-定级报告') throw new Error('新系统附件名没有更新');
    applySystemSnapshot(project, first);
  });
  assert(await page.locator('#run_date').inputValue() === '2024-06', '仅年月回填失败');
  assert(await page.locator('#interconnect_other').inputValue() === '单向交换', '互联说明回填失败');
  assert(await page.locator('#net_type_other').inputValue() === '内网', '网络性质说明回填失败');
  return {passed: true, interconnectOptions: options.length, sharedDropdowns: shared};
}
