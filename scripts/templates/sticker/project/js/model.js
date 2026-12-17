/* 彩色贴纸风 · 统一状态模型（新集起点）
 *
 * 本片所有关键数值、状态、对比项都从这里取值，渲染层不得写死数字。
 * 开始新集时，将下面的占位数据替换为本集原理与数值校验。
 */
'use strict';

const MODEL = (() => {
  const META = {
    topic: '示例主题',
    unit: '单位',
  };

  const STATES = {
    before: { phase: 'before', value: 100 },
    after: { phase: 'after', value: 0 },
  };

  return { META, STATES };
})();
