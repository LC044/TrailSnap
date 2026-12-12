const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const ts = require("typescript");

const filename = path.resolve(__dirname, "../../src/api/nav.ts");

function loadNavApi(request) {
  const source = ts.transpileModule(fs.readFileSync(filename, "utf8"), {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
    },
  }).outputText;
  const exported = {};
  vm.runInThisContext(`(function(require,exports){${source}\n})`, { filename })(
    () => ({ default: request }),
    exported,
  );
  return exported.navApi;
}

function items(name) {
  return {
    items: [
      {
        entity_type: "album",
        entity_id: "1",
        name,
        cover_photo_id: null,
        cover_photo_face_rect: null,
        route_path: "/album/1",
        photo_count: 3,
      },
    ],
  };
}

async function withFakeClock(fn) {
  const realNow = Date.now;
  let now = 1000000;
  Date.now = () => now;
  try {
    await fn({
      advance: (ms) => {
        now += ms;
      },
    });
  } finally {
    Date.now = realNow;
  }
}

test("导航列表在 TTL 内命中缓存，过期后重新请求", async () => {
  await withFakeClock(async ({ advance }) => {
    let calls = 0;
    const request = {
      get: async () => {
        calls += 1;
        return { data: items("第" + calls + "次") };
      },
    };
    const navApi = loadNavApi(request);
    const first = await navApi.getItems();
    const second = await navApi.getItems();
    assert.equal(calls, 1);
    assert.equal(second, first);
    assert.equal(first.items[0].name, "第1次");

    advance(59999);
    await navApi.getItems();
    assert.equal(calls, 1, "TTL 未到期不应重新请求");

    advance(2);
    const third = await navApi.getItems();
    assert.equal(calls, 2);
    assert.equal(third.items[0].name, "第2次");
  });
});

test("并发请求共享同一个 in-flight 请求，失败后可重试", async () => {
  let calls = 0;
  let rejectNext = false;
  const request = {
    get: async () => {
      calls += 1;
      if (rejectNext) {
        rejectNext = false;
        throw new Error("boom");
      }
      return { data: items("ok") };
    },
  };
  const navApi = loadNavApi(request);
  const pair = await Promise.all([navApi.getItems(), navApi.getItems()]);
  assert.equal(calls, 1);
  assert.equal(pair[0], pair[1]);

  rejectNext = true;
  await assert.rejects(() => navApi.getItems(true), /boom/);
  const retried = await navApi.getItems(true);
  assert.equal(calls, 3);
  assert.equal(retried.items[0].name, "ok");
});

test("force 参数绕过缓存并重新拉取", async () => {
  let calls = 0;
  const request = {
    get: async () => {
      calls += 1;
      return { data: items("第" + calls + "次") };
    },
  };
  const navApi = loadNavApi(request);
  await navApi.getItems();
  const forced = await navApi.getItems(true);
  assert.equal(calls, 2);
  assert.equal(forced.items[0].name, "第2次");
  const cached = await navApi.getItems();
  assert.equal(calls, 2);
  assert.equal(cached, forced);
});

test("更新与删除导航项会刷新缓存，删除时对实体 ID 做 URL 编码", async () => {
  const calls = { get: 0, put: 0, del: 0 };
  const urls = [];
  const request = {
    get: async () => {
      calls.get += 1;
      return { data: items("旧") };
    },
    put: async (url, body) => {
      calls.put += 1;
      urls.push(url);
      assert.deepEqual(body, {
        items: [{ entity_type: "album", entity_id: "42" }],
      });
      return { data: items("新") };
    },
    delete: async (url) => {
      calls.del += 1;
      urls.push(url);
      return { data: items("已删除") };
    },
  };
  const navApi = loadNavApi(request);
  await navApi.getItems();

  const updated = await navApi.updateItems([
    { entity_type: "album", entity_id: "42" },
  ]);
  assert.equal(updated.items[0].name, "新");
  const afterUpdate = await navApi.getItems();
  assert.equal(calls.get, 1);
  assert.equal(afterUpdate.items[0].name, "新");

  const deleted = await navApi.deleteItem("album", "a b/中文");
  assert.equal(deleted.items[0].name, "已删除");
  assert.equal(
    urls[1],
    "/api/nav/items/album/a%20b%2F%E4%B8%AD%E6%96%87",
  );
  const afterDelete = await navApi.getItems();
  assert.equal(calls.get, 1);
  assert.equal(afterDelete.items[0].name, "已删除");
});

test("clearCache 后再次请求会重新拉取", async () => {
  let calls = 0;
  const request = {
    get: async () => {
      calls += 1;
      return { data: items("第" + calls + "次") };
    },
  };
  const navApi = loadNavApi(request);
  await navApi.getItems();
  navApi.clearCache();
  const fresh = await navApi.getItems();
  assert.equal(calls, 2);
  assert.equal(fresh.items[0].name, "第2次");
});


