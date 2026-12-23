const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const ts = require("typescript");

const srcRoot = path.resolve(__dirname, "../../src");

function loadModule(file, dependencies) {
  const filename = path.resolve(srcRoot, file);
  const source = fs.readFileSync(filename, "utf8");
  const code = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const exported = {};
  vm.runInThisContext(`(function(require,exports){${code}\n})`, { filename })(
    (name) => {
      assert.ok(name in dependencies, `Unexpected dependency: ${name}`);
      return dependencies[name];
    },
    exported,
  );
  return exported;
}

function harness() {
  const calls = { get: [], post: [], delete: [] };
  const request = {
    get: async (url, config) => { calls.get.push([url, config]); return { data: [{ group: "a" }] }; },
    post: async (url, body, config) => { calls.post.push([url, body, config]); return { data: { message: "ok", count: 2 } }; },
    delete: async (url, config) => { calls.delete.push([url, config]); return { data: { message: "ok", count: 1 } }; },
  };
  const store = { token: "token-a" };
  const refresh = loadModule("utils/taskRefresh.ts", {});
  const tasks = loadModule("api/tasks.ts", {
    "@/utils/request": { default: request },
    "@/config/server": { toServerUrl: (p) => `http://server${p}` },
    "@/stores/user": { useUserStore: () => store },
    "@/utils/taskRefresh": refresh,
  });
  return { api: tasks.tasksApi, calls, store };
}

test("全部重试失败任务不带类型时提交空参数并返回计数", async () => {
  const h = harness();
  const result = await h.api.retryAllFailedTasks();
  assert.equal(h.calls.post.length, 1);
  const [url, body, config] = h.calls.post[0];
  assert.equal(url, "/api/tasks/retry-all-failed");
  assert.equal(body, null);
  assert.deepEqual(config.params, {});
  assert.deepEqual(result, { message: "ok", count: 2 });
});

test("全部重试失败任务按分类透传 types，空数组退化为不带参数", async () => {
  const h = harness();
  await h.api.retryAllFailedTasks(["OCR", "EMBEDDING"]);
  assert.deepEqual(h.calls.post[0][2].params, { types: ["OCR", "EMBEDDING"] });

  const h2 = harness();
  await h2.api.retryAllFailedTasks([]);
  assert.deepEqual(h2.calls.post[0][2].params, {});
});

test("任务总览状态在缓存有效期内复用请求，切换账号后重新拉取", async () => {
  const h = harness();
  const first = await h.api.getGroupedStatus();
  const second = await h.api.getGroupedStatus();
  assert.equal(h.calls.get.length, 1);
  assert.deepEqual(first, second);
  assert.equal(h.calls.get[0][0], "/api/tasks/grouped-status");

  h.store.token = "token-b";
  await h.api.getGroupedStatus();
  assert.equal(h.calls.get.length, 2, "账号变化后不应命中旧缓存");
});

test("全部重试后任务总览缓存失效，下次读取重新请求", async () => {
  const h = harness();
  await h.api.getGroupedStatus();
  assert.equal(h.calls.get.length, 1);
  await h.api.retryAllFailedTasks(["OCR"]);
  await h.api.getGroupedStatus();
  assert.equal(h.calls.get.length, 2, "重试后总览缓存应失效");
});

test("删除失败任务与单任务重试走各自接口且不误伤总览缓存", async () => {
  const h = harness();
  await h.api.deleteFailedTasks(["OCR"]);
  assert.equal(h.calls.delete[0][0], "/api/tasks/failed");
  assert.deepEqual(h.calls.delete[0][1].params, { types: ["OCR"] });

  await h.api.retryTask("task-1");
  assert.equal(h.calls.post[0][0], "/api/tasks/task-1/retry");

  await h.api.getGroupedStatus();
  await h.api.getGroupedStatus();
  assert.equal(h.calls.get.length, 1, "删除与单任务重试不应使总览缓存失效");
});
