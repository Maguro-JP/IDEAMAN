import assert from 'node:assert/strict';
import { test } from 'node:test';

import { combine, DEFAULT_LEXICON, Ideas, inspect, parseExpansion, signature, think } from '../src/index.ts';
import type { Complete } from '../src/index.ts';

/** 小さいローカル LLM のふり。頼まれた形を見て答える。 */
function fakeLocal(opts: { broken?: number; pick?: string } = {}): Complete & { prompts: string[] } {
  let n = 0;
  const prompts: string[] = [];
  const fn = (async (_system: string, prompt: string) => {
    prompts.push(prompt);
    if (prompt.includes('番号だけ')) return opts.pick ?? '2';
    if (prompt.includes('直した案')) return '弱いところ: 続かない\n直した案: 通知を一日一回にまとめ、まとめた件数を件名に出す。\n根拠: 件数が分かれば開かずに済む\n最初の一手: 昨日の通知の件数を 1 日ぶん数える';
    n++;
    if (opts.broken && n <= opts.broken) return 'えーと、いい案ですね。';
    const m = prompt.match(/「(.+?)」についての/);
    const material = m ? m[1] : '通知';
    return `案: ${material}を一日一回の便にまとめて、届く時刻を利用者が選べるようにする（${n}）\n根拠: 外の話でまとめて送ると解約が減った\n最初の一手: まず${material}の送信記録を1週間ぶん数える`;
  }) as Complete & { prompts: string[] };
  fn.prompts = prompts;
  return fn;
}

const BASE = {
  lexicon: DEFAULT_LEXICON,
  theme: '予約',
  materials: ['通知'],
  findings: [{ material: '通知', title: '通知をまとめたら解約が減った話', summary: 'まとめて送る形にした。', url: 'https://example.com/a' }],
};

test('考える: 展開 → 検品 → 比べる → 直す。呼ぶ回数は 案の数 + 2 まで', async () => {
  const llm = fakeLocal();
  const t = await think({ ...BASE, complete: llm, drafts: 4, seed: 1 });
  assert.equal(t.source, 'thought');
  assert.ok(t.calls <= 4 + 2, String(t.calls));
  assert.ok(t.text.includes('通知'));
  assert.ok(t.why && t.firstStep);
  // 同じ答えの言い回しは「ほかの案と同じ」で捨てる（重なりの検品）
  assert.ok(t.drafts.some((d) => d.rejected === 'ほかの案と同じ'));
});

test('外の話の中身はアプリが渡す。場所（URL）は渡さない', async () => {
  const llm = fakeLocal();
  await think({ ...BASE, complete: llm, drafts: 2, seed: 3 });
  assert.ok(llm.prompts.some((p) => p.includes('まとめて送る形にした')));
  assert.ok(llm.prompts.every((p) => !p.includes('https://')));
  assert.ok(llm.prompts.every((p) => p.length < 1600), '小さいモデルの文脈に収める');
});

test('形が崩れた答えは捨て、全部だめなら型のまま出す', async () => {
  const t = await think({ ...BASE, complete: fakeLocal({ broken: 99 }), drafts: 3, seed: 5 });
  assert.equal(t.source, 'engine');
  assert.ok(t.text && !/[{}]/.test(t.text));
  assert.ok(t.drafts.every((d) => d.rejected === '形が崩れた'));
  const down = await think({ ...BASE, complete: async () => { throw new Error('落ちた'); }, drafts: 2, seed: 5 });
  assert.equal(down.source, 'engine');
});

test('番号が読めなくても、アプリの点で選ぶ', async () => {
  const t = await think({ ...BASE, complete: fakeLocal({ pick: 'どれも良いです' }), drafts: 3, seed: 7 });
  assert.equal(t.source, 'thought');
});

test('検品: 材料が無い・ありきたり・長すぎる・記号を捨てる', () => {
  const ok = { idea: '通知を一日一回の便にまとめる', why: 'x', firstStep: 'まず数える' };
  assert.equal(inspect(ok, '通知', []), null);
  assert.equal(inspect({ ...ok, idea: '在庫を一日一回の便にまとめる' }, '通知', []), '材料が入っていない');
  assert.equal(inspect({ ...ok, idea: '通知の仕組みを改善する' }, '通知', []), 'ありきたり');
  assert.equal(inspect({ ...ok, idea: '通知'.repeat(50) }, '通知', []), '長すぎる');
  assert.equal(inspect({ ...ok, firstStep: 'https://example.com を見る' }, '通知', []), '場所や記号が混ざった');
  assert.deepEqual(parseExpansion('案：A を変える案です\n根拠: B\n最初の一手: C'), { idea: 'A を変える案です', why: 'B', firstStep: 'C' });
  assert.equal(parseExpansion('案だけ'), null);
});

test('ほかのツールからは Ideas.think() で同じ機能を使える。AI が無ければ next() と同じ', async () => {
  const ideas = new Ideas({ complete: fakeLocal() });
  ideas.setTheme('予約', ['通知', '在庫']);
  const idea = await ideas.think({ drafts: 3 });
  assert.equal(idea.source, 'ai');
  assert.ok(idea.firstStep && idea.thought);
  await ideas.rate(idea.id, 1);
  const plain = await new Ideas().think();
  assert.equal(plain.source, 'engine');
});

test('つなぎ方: ローカルを先に試し、答えが無いときだけサーバーに頼む', async () => {
  const { local, first } = await import('../src/index.ts');
  const asked: string[] = [];
  const server: Complete = async () => {
    asked.push('server');
    return 'サーバーの答え';
  };
  const down = local(() => {
    asked.push('local');
    throw new Error('落ちた');
  });
  assert.equal(await first(down, server)?.('s', 'p'), 'サーバーの答え');
  assert.deepEqual(asked, ['local', 'server']);
  asked.length = 0;
  assert.equal(await first(local(() => '手元の答え'), server)?.('s', 'p'), '手元の答え');
  assert.deepEqual(asked, []);
  assert.equal(first(undefined, null), undefined);
});

test('外の話の側面は題から読み、読めない話は問いにだけ使う', () => {
  const seen = new Set<string>();
  for (let seed = 0; seed < 3000; seed++) {
    const s = combine({ lexicon: DEFAULT_LEXICON, materials: ['通知'], seed, findings: [{ material: '通知', title: '通信障害で通知が届かない' }] });
    if (!s.slots.finding) continue;
    seen.add(s.templateId);
    assert.equal(s.slots.aspect, '失敗したときの挙動');
  }
  assert.deepEqual([...seen].sort(), ['news_borrow', 'news_link', 'news_move']);
  for (let seed = 0; seed < 1000; seed++) {
    const s = combine({ lexicon: DEFAULT_LEXICON, materials: ['通知'], seed, findings: [{ material: '通知', title: '通知のある暮らし' }] });
    if (s.slots.finding) assert.equal(s.templateId, 'news_link');
  }
});

test('材料が人のときは、人に使える側面だけにする', () => {
  const fits = new Set((DEFAULT_LEXICON.pools.aspects ?? []).filter((t) => t.people).map((t) => t.term));
  assert.ok(fits.size > 0);
  for (let seed = 0; seed < 1500; seed++) {
    const { slots } = combine({ lexicon: DEFAULT_LEXICON, materials: ['参加者'], seed });
    for (const k of ['aspect', 'aspect_q', 'mechanism_aspect']) if (slots[k]) assert.ok(fits.has(slots[k] as string), JSON.stringify(slots));
  }
});

test('直した案には、根拠と最初の一手もそろえる。欠けていたら直す前のまま', async () => {
  const t = await think({ ...BASE, complete: fakeLocal(), drafts: 2, seed: 1 });
  assert.ok(t.text.includes('件名') && t.why === '件数が分かれば開かずに済む' && t.firstStep?.includes('昨日'));
  const llm = fakeLocal();
  const half: Complete = async (system, prompt) => {
    const reply = (await llm(system, prompt)) as string;
    return prompt.includes('直した案') ? reply.split('\n').slice(0, 2).join('\n') : reply;
  };
  const u = await think({ ...BASE, complete: half, drafts: 2, seed: 1 });
  assert.ok(!u.text.includes('件名') && u.why?.includes('解約が減った'));
});

test('材料に入っている側面を重ねない。話が違えば別の案。空の欄を次の行で埋めない', () => {
  const signs = ['レジのシステム障害で現金のみ', 'レジの不具合で二重決済'].map((title) => {
    const out = new Set<string>();
    for (let seed = 0; seed < 600; seed++) {
      const s = combine({ lexicon: DEFAULT_LEXICON, materials: ['レジ'], seed, findings: [{ material: 'レジ', title }] });
      if (s.slots.finding) out.add(signature(s));
    }
    return out;
  });
  assert.ok(signs[0]!.size > 0 && [...signs[0]!].every((x) => !signs[1]!.has(x)));
  for (let seed = 0; seed < 1500; seed++) {
    const { slots } = combine({ lexicon: DEFAULT_LEXICON, materials: ['待ち時間'], seed });
    assert.ok(slots.aspect !== '待ち時間' && slots.mechanism_aspect !== '待ち時間', JSON.stringify(slots));
  }
  assert.equal(parseExpansion('案: x\n根拠:\n最初の一手: y'), null);
});
