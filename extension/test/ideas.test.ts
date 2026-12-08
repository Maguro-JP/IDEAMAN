import assert from 'node:assert/strict';
import { test } from 'node:test';

import { DEFAULT_LEXICON, Ideas, anthropic, combine, keywords, openAICompatible, render } from '../src/index.ts';
import type { StorageLike } from '../src/index.ts';

class Mem implements StorageLike {
  items = new Map<string, string>();
  getItem(k: string) {
    return this.items.get(k) ?? null;
  }
  setItem(k: string, v: string) {
    this.items.set(k, v);
  }
}

const FINDINGS = [
  { material: '通知', title: '通知を一日一回にまとめたら解約が減った話', url: 'https://example.com/a' },
];

test('3000 件作って、文が壊れない（差し込みの残り、材料の重なり、括弧の崩れ）', () => {
  const seen = new Set<string>();
  for (let seed = 0; seed < 3000; seed++) {
    for (const materials of [['通知', '在庫'], []]) {
      const s = combine({ lexicon: DEFAULT_LEXICON, materials, findings: materials.length ? FINDINGS : [], seed });
      const text = render(s, DEFAULT_LEXICON);
      assert.ok(!/[{}]/.test(text), text);
      assert.ok(!text.includes('通知と通知') && !text.includes('在庫と在庫'), text);
      assert.equal((text.match(/「/g) ?? []).length, (text.match(/」/g) ?? []).length, text);
      if (!materials.length) assert.ok(!('material' in s.slots), text);
      seen.add(s.templateId);
    }
  }
  // どの型も一度は選ばれる（選ばれない型は、条件の取り違えのしるし）
  assert.deepEqual([...seen].sort(), DEFAULT_LEXICON.templates.map((t) => t.id).sort());
});

test('同じ seed なら同じ種', () => {
  const a = combine({ lexicon: DEFAULT_LEXICON, materials: ['通知'], seed: 42 });
  const b = combine({ lexicon: DEFAULT_LEXICON, materials: ['通知'], seed: 42 });
  assert.deepEqual(a, b);
});

test('AI が無くても、鍵が無くても案が出る。見出しと「なぜ来たか」が付く', async () => {
  const ideas = new Ideas();
  ideas.setTheme('予約', ['通知', '締切', '在庫']);
  for (let i = 0; i < 30; i++) {
    const idea = await ideas.next();
    assert.equal(idea.source, 'engine');
    assert.ok(idea.text);
    assert.equal(idea.about.theme, '予約');
    assert.ok(['通知', '締切', '在庫'].includes(idea.about.material as string), idea.text);
    assert.ok(idea.title.startsWith(idea.about.material as string));
  }
});

test('AI が整えた文は使い、落ちた・長すぎた・箇条書きのときは型のまま', async () => {
  const outputs: Array<() => Promise<string | null>> = [
    async () => '通知は一日一回で足りる。',
    async () => {
      throw new Error('モデルが落ちた');
    },
    async () => '- 箇条書き\n- だめ',
    async () => 'あ'.repeat(500),
    async () => null,
  ];
  for (const [i, out] of outputs.entries()) {
    const ideas = new Ideas({ complete: () => out() });
    ideas.setTheme('予約', ['通知']);
    const idea = await ideas.next();
    assert.equal(idea.source, i === 0 ? 'ai' : 'engine', String(i));
  }
});

test('AI が返事をしないときは、待ちすぎずに型のまま出す', async () => {
  const ideas = new Ideas({ complete: () => new Promise(() => {}), timeoutMs: 50 });
  ideas.setTheme('予約', ['通知']);
  assert.equal((await ideas.next()).source, 'engine');
});

test('外の話は材料に触れているものだけ残り、その材料に当てて使われる', async () => {
  const ideas = new Ideas();
  ideas.setTheme('予約', ['通知', '在庫', 'api']);
  const kept = ideas.addFindings([
    { title: '通知を一日一回にまとめたら解約が減った話', url: 'https://example.com/a' },
    { title: '新しい駅ビルが来春に開業する話', url: 'https://example.com/b' },
    { title: 'Venture capital flows into new markets', url: 'https://example.com/c' },
    { title: '在庫の数え方を変えた小さな店の一年', url: 'http://example.com/d' },
    { title: '短い', url: 'https://example.com/e' },
  ]);
  assert.equal(kept, 1); // capital の中の api には当たらない。http と短すぎる題は捨てる
  let used = 0;
  for (let i = 0; i < 200; i++) {
    const idea = await ideas.next();
    if (idea.templateId !== 'news_link') continue;
    used++;
    assert.equal(idea.about.material, '通知');
    assert.equal(idea.reference, 'https://example.com/a');
    assert.ok(idea.text.includes('「通知を一日一回にまとめたら解約が減った話」'));
  }
  assert.ok(used > 0, '持ち込んだ話を使う案が出なかった');
});

test('語を少しずつ覚え、人が外した語は覚え直さない', () => {
  const ideas = new Ideas();
  ideas.setTheme('予約', ['通知']);
  const code = 'notifyQueue.flush(); notifyQueue.push(); retryPolicy retryPolicy 予約枠 予約枠 督促 督促 待機列 待機列';
  const first = ideas.learnFrom([code]);
  assert.ok(first.length >= 1 && first.length <= 3, String(first));
  ideas.dropMaterials(first);
  for (let i = 0; i < 5; i++) {
    const again = ideas.learnFrom([code]);
    assert.ok(!again.some((w) => first.includes(w)), String(again));
  }
  assert.ok(!ideas.theme.materials.some((w) => first.includes(w)));
});

test('評価が次の案に効く（好いた材料が多く出る。何度か回して平均で見る）', async () => {
  let before = 0;
  let after = 0;
  for (let run = 0; run < 10; run++) {
    const ideas = new Ideas();
    ideas.setTheme('予約', ['通知', '締切', '在庫', '請求', '会員']);
    const count = async () => {
      let n = 0;
      for (let i = 0; i < 40; i++) if ((await ideas.next()).about.material === '請求') n++;
      return n;
    };
    before += await count();
    for (let i = 0; i < 40; i++) {
      const idea = await ideas.next();
      await ideas.rate(idea.id, idea.about.material === '請求' ? 1 : -1);
    }
    after += await count();
  }
  assert.ok(after > before * 1.3, `前 ${before} / 後 ${after}`);
});

test('状態は渡した置き場に残り、作り直しても続きから。壊れた置き場でも落ちない', async () => {
  const storage = new Mem();
  const a = new Ideas({ storage });
  a.setTheme('予約', ['通知']);
  const idea = await a.next();
  const b = new Ideas({ storage });
  assert.deepEqual(b.theme.materials, ['通知']);
  await b.rate(idea.id, 1);
  storage.setItem('ideaman.state.v1', '{こわれている');
  const c = new Ideas({ storage });
  assert.ok((await c.next()).text);
  const full: StorageLike = { getItem: () => null, setItem: () => { throw new Error('いっぱい'); } };
  assert.ok((await new Ideas({ storage: full }).next()).text);
});

test('材料にならない文や記号は受けない', async () => {
  const ideas = new Ideas();
  ideas.setTheme('予約', ['通知', '締切をどうするか決めきれていない', 'a b', '{x}', '']);
  assert.deepEqual(ideas.theme.materials, ['通知']);
  await assert.rejects(ideas.rate('i999', 1), /ありません/);
});

test('Claude API の呼び方（ブラウザのときだけ見出しを足す。失敗の本文は出さない）', async () => {
  const sent: Array<{ url: string; headers: Record<string, string>; body: any }> = [];
  const fake = (async (url: string, init: RequestInit) => {
    sent.push({ url, headers: init.headers as Record<string, string>, body: JSON.parse(init.body as string) });
    return new Response(JSON.stringify({ content: [{ type: 'text', text: ' 整えた文。 ' }] }), { status: 200 });
  }) as unknown as typeof fetch;
  assert.equal(await anthropic({ apiKey: 'sk-ant-x', fetch: fake })('sys', 'p'), '整えた文。');
  await anthropic({ apiKey: 'sk-ant-x', fetch: fake, browser: true, model: 'claude-sonnet-5' })('sys', 'p');
  assert.equal(sent[0]?.url, 'https://api.anthropic.com/v1/messages');
  assert.equal(sent[0]?.headers['x-api-key'], 'sk-ant-x');
  assert.equal(sent[0]?.headers['anthropic-version'], '2023-06-01');
  assert.ok(!('anthropic-dangerous-direct-browser-access' in (sent[0]?.headers ?? {})));
  assert.equal(sent[1]?.headers['anthropic-dangerous-direct-browser-access'], 'true');
  assert.equal(sent[1]?.body.model, 'claude-sonnet-5');
  const refused = (async () => new Response('bad key sk-ant-x', { status: 401 })) as unknown as typeof fetch;
  await assert.rejects(anthropic({ apiKey: 'sk-ant-x', fetch: refused })('s', 'p'), (e: Error) => !e.message.includes('sk-ant-x'));
});

test('ローカル LLM（OpenAI 互換）の呼び方', async () => {
  let url = '';
  const fake = (async (u: string) => {
    url = u;
    return new Response(JSON.stringify({ choices: [{ message: { content: '整えた。' } }] }), { status: 200 });
  }) as unknown as typeof fetch;
  const complete = openAICompatible({ baseUrl: 'http://localhost:11434/v1/', model: 'qwen3', fetch: fake });
  assert.equal(await complete('s', 'p'), '整えた。');
  assert.equal(url, 'http://localhost:11434/v1/chat/completions');
});

test('語の拾い方: 2 回以上出た語だけ、識別子は語に分ける', () => {
  const words = keywords(['fetchUserProfile(); fetchUserProfile(); 予約枠 予約枠 一度だけ']);
  assert.ok(words.includes('fetch') && words.includes('user') && words.includes('profile'));
  assert.ok(words.includes('予約枠'));
  assert.ok(!words.includes('一度'));
});

const RSS = `<?xml version="1.0"?><rss><channel>
<item><title><![CDATA[通知を一日一回にまとめたら解約が減った]]></title><link>https://example.com/a</link>
<description>&lt;p&gt;まとめて送る形にした。&lt;/p&gt;</description></item>
<item><title>駅ビルが来春に開業する予定です</title><link>https://example.com/b</link><description>関係の無い話。</description></item>
<item><title>小さな店が数え方を変えた一年の記録</title><link>https://example.com/c</link><description>在庫の棚卸しを毎週にした。</description></item>
</channel></rss>`;
const ATOM = `<feed><entry><title>締切を前倒しにした開発チームの話</title><link href="https://example.com/d"/><summary>締切を二日早めた。</summary></entry></feed>`;

test('フィードを読むのはアプリ。材料に触れる話だけを溜め、要約で判定する', async () => {
  const fake = (async (url: string) =>
    new Response(url.includes('atom') ? ATOM : RSS, { status: 200 })) as unknown as typeof fetch;
  const ideas = new Ideas();
  ideas.setTheme('予約', ['通知', '在庫', '締切']);
  const r = await ideas.refresh(['https://example.com/rss', 'https://example.com/atom'], { fetch: fake });
  assert.equal(r.read, 4);
  assert.equal(r.kept, 3); // 在庫は題に無く要約にある。駅ビルは捨てる
  assert.deepEqual(r.errors, []);
});

test('外に出られないときは何も足さず、溜めた話で案を作り続ける', async () => {
  const ok = (async () => new Response(RSS, { status: 200 })) as unknown as typeof fetch;
  const offline = (async () => {
    throw new TypeError('fetch failed');
  }) as unknown as typeof fetch;
  const storage = new Mem();
  const online = new Ideas({ storage });
  online.setTheme('予約', ['通知']);
  await online.refresh(['https://example.com/rss'], { fetch: ok });

  const ideas = new Ideas({ storage });
  const r = await ideas.refresh(['https://example.com/rss', 'http://example.com/plain'], { fetch: offline });
  assert.equal(r.kept, 0);
  assert.equal(r.errors.length, 2);
  let used = 0;
  for (let i = 0; i < 100; i++) if ((await ideas.next()).templateId === 'news_link') used++;
  assert.ok(used > 0, '溜めた話が使われなかった');
});

test('ローカル LLM には、外の話の中身をアプリが渡す（LLM は外を見られない）', async () => {
  const prompts: string[] = [];
  const ideas = new Ideas({
    complete: async (_s, p) => {
      prompts.push(p);
      return null;
    },
  });
  ideas.setTheme('予約', ['通知']);
  ideas.addFindings([{ title: '通知を一日一回にまとめたら解約が減った', url: 'https://example.com/a', summary: 'まとめて送る形にした。' }]);
  for (let i = 0; i < 100 && !prompts.some((p) => p.includes('まとめて送る形にした')); i++) await ideas.next();
  assert.ok(prompts.some((p) => p.includes('外の話の中身') && p.includes('まとめて送る形にした')));
  assert.ok(prompts.every((p) => !p.includes('https://')), '場所は渡さない（LLM は開けない）');
});

test('RSS と Atom を読む', async () => {
  const { parseFeed } = await import('../src/index.ts');
  const items = parseFeed(RSS + ATOM);
  assert.equal(items.length, 4);
  assert.equal(items[0]?.title, '通知を一日一回にまとめたら解約が減った');
  assert.equal(items[0]?.summary, 'まとめて送る形にした。');
  assert.equal(items[3]?.link, 'https://example.com/d');
});

test('ストック: 複数持ち、起動したら必ず作り直す', async () => {
  const { STOCK } = await import('../src/index.ts');
  const storage = new Mem();
  const a = new Ideas({ storage });
  a.setTheme('予約', ['通知', '在庫', '締切']);
  const first = await a.list();
  assert.equal(first.length, STOCK);
  assert.equal(new Set(first.map((i) => i.id)).size, STOCK);

  const b = new Ideas({ storage }); // 次の起動
  const r = await b.start();
  assert.equal(r.withdrawn, STOCK);
  const fresh = await b.list();
  assert.equal(fresh.length, STOCK);
  assert.ok(fresh.every((i) => !first.some((f) => f.id === i.id)), '前の起動の案が残った');
});

test('ストック: 選んだ案は外れて作り足し、不採用の案は取り下げる', async () => {
  const { STOCK } = await import('../src/index.ts');
  const ideas = new Ideas();
  ideas.setTheme('予約', ['通知', '在庫']);
  const list = await ideas.list();
  const taken = await ideas.choose(list[0]!.id);
  assert.equal(taken.id, list[0]!.id);
  await ideas.rate(list[1]!.id, -1);
  const after = await ideas.list();
  assert.equal(after.length, STOCK);
  assert.ok(!after.some((i) => i.id === list[0]!.id || i.id === list[1]!.id));
  await assert.rejects(ideas.choose(list[1]!.id), /ストックにありません/);
});

test('ストック: 長く選ばれない案と、何度見せても選ばれない案は取り下げる', async () => {
  const { MAX_SHOWN, STALE_HOURS } = await import('../src/index.ts');
  let now = new Date('2026-11-29T00:00:00Z');
  const ideas = new Ideas({ now: () => now });
  ideas.setTheme('予約', ['通知', '在庫']);
  const first = await ideas.list();
  for (let i = 1; i < MAX_SHOWN; i++) await ideas.list();
  const shownOut = await ideas.list(); // MAX_SHOWN 回見せたあとの一覧
  assert.ok(shownOut.every((i) => !first.some((f) => f.id === i.id)), '何度見せても残った');

  const kept = shownOut.map((i) => i.id);
  now = new Date(now.getTime() + (STALE_HOURS + 1) * 3_600_000);
  assert.ok((await ideas.fill()) >= 1);
  assert.ok((await ideas.list()).every((i) => !kept.includes(i.id)), '古い案が残った');
});

test('取り下げた案がまた作られるのは止めない（同じ組を禁止しない）', async () => {
  const ideas = new Ideas();
  ideas.setTheme('予約', ['通知']);
  const texts = new Set<string>();
  for (let i = 0; i < 40; i++) {
    const [x] = await ideas.list();
    texts.add(x!.text);
    await ideas.rate(x!.id, -1);
  }
  assert.ok(texts.size > 1);
});

test('鮮度: 定期的にフィードを読み直し、新しい話が入ったらストックを作り直す', async () => {
  const { REFRESH_MINUTES, STALE_HOURS, FINDING_HOURS } = await import('../src/index.ts');
  let now = new Date('2026-11-29T07:00:00Z');
  let feed = RSS;
  let reads = 0;
  const fake = (async () => {
    reads++;
    return new Response(feed, { status: 200 });
  }) as unknown as typeof fetch;
  const ideas = new Ideas({ now: () => now });
  ideas.setTheme('予約', ['通知', '在庫', '締切']);
  await ideas.start(['https://example.com/rss'], { fetch: fake });
  const before = (await ideas.list()).map((i) => i.id);

  now = new Date(now.getTime() + (REFRESH_MINUTES - 1) * 60_000);
  await ideas.tick(['https://example.com/rss'], { fetch: fake });
  assert.equal(reads, 1, '間をあけずに読み直した');

  feed = ATOM; // 新しい話が来た
  now = new Date(now.getTime() + 2 * 60_000);
  const r = await ideas.tick(['https://example.com/rss'], { fetch: fake });
  assert.equal(reads, 2);
  assert.equal(r.refreshed?.kept, 1);
  const after = (await ideas.list()).map((i) => i.id);
  assert.ok(!after.some((id) => before.includes(id)), '新しい話が入ったのに前の案が残った');

  assert.ok(STALE_HOURS <= 3, '取り下げまでが長すぎる（朝見たら昨日の案になる）');
  now = new Date(now.getTime() + (FINDING_HOURS + 1) * 3_600_000);
  await ideas.fill();
  for (let i = 0; i < 60; i++) assert.notEqual((await ideas.next()).templateId, 'news_link', '古い話を使った');
});

test('auto: 一定の間で回り、止められる', async () => {
  const ideas = new Ideas();
  ideas.setTheme('予約', ['通知']);
  const stop = ideas.auto([], { everyMs: 10 });
  await new Promise((r) => setTimeout(r, 40));
  stop();
  assert.equal((await ideas.list()).length > 0, true);
});

test('採用でも不採用でも、減ったらすぐ作り足す（どの操作のあとも本数は同じ）', async () => {
  const { STOCK } = await import('../src/index.ts');
  const storage = new Mem();
  const ideas = new Ideas({ storage });
  ideas.setTheme('予約', ['通知', '在庫', '締切']);
  const count = () => (JSON.parse(storage.getItem('ideaman.state.v1') as string).stock as unknown[]).length;
  await ideas.start();
  assert.equal(count(), STOCK);
  for (let i = 0; i < 20; i++) {
    const [a, b] = await ideas.list();
    if (i % 3 === 0) await ideas.choose(a!.id);
    else if (i % 3 === 1) await ideas.rate(b!.id, -1);
    else await ideas.next();
    assert.equal(count(), STOCK, `${i} 回目のあとに減ったまま`);
  }
});

test('auto: 落ちた理由を捨てずに、組み込み先に渡す', async () => {
  const errors: unknown[] = [];
  const ideas = new Ideas({ storage: { getItem: () => { throw new Error('読めない'); }, setItem: () => {} } });
  const boom = (async () => { throw new Error('x'); }) as unknown as typeof fetch;
  const original = ideas.tick.bind(ideas);
  ideas.tick = async () => { throw new Error('見回りが落ちた'); };
  const stop = ideas.auto(['https://example.com/rss'], { everyMs: 10, fetch: boom, onError: (e) => errors.push(e) });
  await new Promise((r) => setTimeout(r, 40));
  stop();
  ideas.tick = original;
  assert.ok(errors.length >= 1 && String(errors[0]).includes('見回りが落ちた'));
});

test('think() でも48時間を超えた外の話を使わない', async () => {
  const hour = 3_600_000;
  let now = 50 * hour;
  const prompts: string[] = [];
  const ideas = new Ideas({ now: () => new Date(now), complete: async (_system, prompt) => {
    prompts.push(prompt);
    return null;
  } });
  ideas.setTheme('予約', ['通知']);
  const stale = '通知の古い調査で分かった配信先の選び方';
  const boundary = '通知の新しい調査で分かった配信回数の決め方';
  assert.equal(ideas.addFindings([{ title: stale }]), 1);
  now += 1;
  assert.equal(ideas.addFindings([{ title: boundary }]), 1);
  now += 48 * hour;
  await ideas.think({ drafts: 5 });
  assert.ok(prompts.some((p) => p.includes(boundary)));
  assert.ok(prompts.every((p) => !p.includes(stale)));
});

test('think() の繰り返しでも評価できる案は最新200件', async () => {
  const storage = new Mem();
  const ideas = new Ideas({ storage, complete: async () => null });
  ideas.setTheme('予約', ['通知']);
  for (let i = 0; i < 201; i++) await ideas.think({ drafts: 1 });
  const [raw] = storage.items.values();
  const ids = Object.keys(JSON.parse(raw as string).ideas);
  assert.equal(ids.length, 200);
  assert.equal(ids[0], 'i2');
  assert.equal(ids.at(-1), 'i201');
  await assert.rejects(ideas.rate('i1', 1), RangeError);
});
