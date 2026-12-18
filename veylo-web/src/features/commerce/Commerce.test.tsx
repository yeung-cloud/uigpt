import type { AdminOverview } from '../../types/commerce';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { useVeyloStore as store } from '../../store/useVeyloStore';
import { AuthGate } from '../auth/AuthGate';
import { McpWorkspace } from '../mcp/McpWorkspace';
import { SettingsPage } from '../settings/WorkspaceSettingsDrawer';
import { veyloApi } from '../../lib/apiClient';

const user = { id: 'a', username: 'Alice', email: 'a@example.test', memory_enabled: false,
  commercial: true, source: 'personal' as const, credits: 23, role: 'user' as const };
const services = { source: user.source, keys: ['openai'], models: [], tools: [], prices: {} };
const calls: { path: string; body: unknown; method: string }[] = [];
const responses: Record<string, unknown> = {};
beforeEach(() => {
  Object.assign(responses, {
    '/auth/options': { registration_open: true, verification_required: true },
    '/auth/code': {ok:true}, '/auth/reset': {ok:true},
    '/services': services, '/models': [], '/me': user, '/credits/ledger': [],
  });
  vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit) => {
    const path = url.split('/api/v1')[1];
    calls.push({ path, body: init.body && JSON.parse(String(init.body)), method: init.method ?? 'GET' });
    return Response.json(responses[path] ?? { detail: '拒绝请求' }, { status: path in responses ? 200 : 400 });
  }));
  store.setState({ user });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  veyloApi.logout();
  localStorage.clear();
  store.setState(store.getInitialState(), true);
  calls.length = 0;
  for (const path of Object.keys(responses)) delete responses[path];
});

function fill(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), {target: {value}});
}

it('按注册或找回密码发送验证码，重置密码后返回登录', async () => {
  render(<AuthGate />);
  fireEvent.click(await screen.findByText('创建新账号'));
  fill('邮箱', user.email);
  fireEvent.click(screen.getByText('发送验证码'));
  await waitFor(() => expect(calls.at(-1)?.body).toEqual({email: user.email, purpose:'register'}));
  fireEvent.click(screen.getByText('账号登录'));
  fireEvent.click(screen.getByText('忘记密码？'));
  fill('邮箱', user.email);
  fireEvent.click(screen.getByText('发送验证码'));
  await waitFor(() => expect(calls.at(-1)?.body).toEqual({email: user.email, purpose:'reset'}));
  fill('邮箱验证码', '123456');
  fill('新密码', 'test-only!');
  fireEvent.click(screen.getByRole('button', {name:'重置密码'}));
  await screen.findByText('登录 Veylo');
  expect(calls.at(-1)).toMatchObject({ path:'/auth/reset', body:{email:user.email, code:'123456',password:'test-only!'} });
});

it('商业模式只读展示内置工具，普通账户没有后台入口', () => {
  store.setState({mcpServers: [{ id:'private', name:'自定义工具', kind:'custom', status:'connected',
    transport:'stdio', description:'', policy:'prompt', tools:[] }]});
  render(<><McpWorkspace /><SettingsPage /></>);
  expect(screen.queryByText('添加扩展工具')).toBeNull();
  expect(screen.queryByText('自定义工具')).toBeNull();
  expect(screen.queryByText('运营管理')).toBeNull();
  expect(calls.some(c=>c.path.includes('/admin/'))).toBe(false);
});

it('对话、生图和定时计划提交当前来源，失败也不回退', async () => {
  const state = store.getState();
  await state.sendChatMessage('分析这份资料');
  await state.startImageGenerationInStudio('海报');
  await state.createAutomation('周报', '整理', '0 9 * * 1').catch(() => {});
  expect(calls.map(c=>c.path)).toEqual(['/runs','/runs','/automations']);
  for(const call of calls) expect(call.body).toMatchObject({source:'personal'});
});

it('兑换后刷新余额，区分入账、释放、预占及支出', async () => {
  responses['/credits/redeem'] = {amount:10};
  responses['/me'] = {...user, credits:33};
  responses['/credits/ledger'] = ['credited','released','review','debited'].map((state,i)=>({state,id:state,amount:10+i,action:state}));
  render(<SettingsPage />);
  fill('兑换码','  DEMO  ');
  fireEvent.click(screen.getByText('兑换积分'));
  await screen.findByText('+10');
  expect(calls.find(c=>c.path==='/credits/redeem')?.body).toEqual({code:'DEMO'});
  expect(store.getState().user?.credits).toBe(33);
  expect(screen.getByText('+11')).toBeTruthy();
  expect(screen.getByText('待核对')).toBeTruthy();
  expect(screen.getByText('-13')).toBeTruthy();
});

it('验证错误不得将原始密钥回显在错误消息', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => Response.json({detail:[{input:'sensitive-input'}]},{status:422})));
  await expect(veyloApi.register('demo',user.email,'sensitive-input')).rejects.not.toThrow('sensitive-input');
});

it('切换成功后刷新模型，个人密钥只发往个人接口且不持久化', async () => {
  store.setState({ services });
  responses['/services/source'] = { ok:true };
  responses['/services'] = {...services, source:'platform'};
  responses['/models'] = [{id:'one',available:true}];
  responses['/services/keys/openai'] = { ok:true };
  vi.spyOn(window,'confirm').mockReturnValue(true);
  render(<SettingsPage />);
  fill('新任务服务来源','platform');
  await waitFor(()=>expect(store.getState().services?.source).toBe('platform'));
  expect(calls[0]).toMatchObject({method:'PUT',body:{source:'platform'}});
  expect(store.getState().models[0].id).toBe('one');
  fill('个人 OpenAI','sample-value');
  fireEvent.click(screen.getByText('替换'));
  await waitFor(()=>expect(calls.filter(c=>c.path==='/models')).toHaveLength(2));
  expect(calls.find(c=>c.path==='/services/keys/openai')).toMatchObject({method:'PUT',body:{key:'sample-value'}});
  expect(screen.queryByDisplayValue('sample-value')).toBeNull();
  expect(JSON.stringify(store.getState())).not.toContain('sample-value');
  expect(JSON.stringify(localStorage)).not.toContain('sample-value');
});

const overview: AdminOverview = {
  stats:{runs:50,input_tokens:40,output_tokens:30,spent:20},users:[{...user,is_active:true,held_credits:3}],
  audit:[], keys:[], codes:[], reviews:[], catalog:['one'],
  config:{registration_open:true,gift:100,max_upload_mb:20,max_storage_mb:50,max_parallel:1,max_output_tokens:100,
    models:['one'],default_model:'one',tools:[],prices:{'one:input':0,'one:output':0.5},mail_from:'',mail_host:'',mail_port:587,mail_user:''},
};

async function openAdmin(extra: Partial<AdminOverview> = {}) {
  responses['/admin/overview'] = {...overview, ...extra};
  responses['/me'] = {...user,id:'admin',role:'admin'};
  store.setState({ user:{...user,id:'admin',role:'admin'},authLoading:false,activeTab:'admin',bootstrapSession:vi.fn() });
  vi.spyOn(window,'confirm').mockReturnValue(true);
  vi.spyOn(window,'prompt').mockReturnValue('调试 / 原因');
  const { App } = await import('../../App');
  render(<App />);
  await screen.findByText('账号管理');
}

it('后台调账失败重试保留相同请求编号，金额和原因完整提交', async () => {
  await openAdmin();
  fireEvent.click(screen.getByText('账号管理'));
  fill('调整积分','-2');
  fill('操作原因','退款纠正');
  fireEvent.click(screen.getByText('确认调账'));
  await screen.findByText('拒绝请求');
  const first = calls.find(c=>c.path.endsWith('/adjust'))!;
  expect(first).toMatchObject({path:'/admin/users/a/adjust',body:{amount:-2,reason:'退款纠正',request_id:expect.any(String)}});
  fireEvent.click(screen.getByText('确认调账'));
  await waitFor(()=>expect(calls.filter(c=>c.path.endsWith('/adjust'))).toHaveLength(2));
  expect(calls.at(-1)).toEqual(first);
});

it('后台保存完整运营配置，区分免费和未定价', async () => {
  await openAdmin();
  fireEvent.click(screen.getByText('运营设置'));
  fill('搜索 / 次 单价','0');
  fireEvent.click(screen.getByText('保存设置'));
  await waitFor(()=>expect(calls.find(c=>c.path==='/admin/config')?.body).toEqual({
    ...overview.config,prices:{...overview.config.prices,search:0}
  }));
  expect(reasonFor('/admin/config')).toBe(encodeURIComponent('调试 / 原因'));
});

it('关闭注册时仍可找回密码，界面不提交注册请求', async () => {
  responses['/auth/options'] = { registration_open:false, verification_required:true };
  render(<AuthGate />);
  await screen.findByText('忘记密码？');
  expect(screen.queryByText('创建新账号')).toBeNull();
  expect(calls.map(call=>call.path)).toEqual(['/auth/options']);
});

it('验证码只提交给注册接口，不提交角色或余额', async () => {
  render(<AuthGate />);
  fireEvent.click(await screen.findByText('创建新账号'));
  fill('用户名',user.username);
  fill('邮箱',user.email);
  fill('邮箱验证码','000123');
  fill('密码','test-only!');
  fireEvent.click(screen.getByText('创建账号并进入'));
  await screen.findByText('拒绝请求');
  expect(calls.at(-1)).toEqual({path:'/auth/register',method:'POST',body:{
    username:user.username,email:user.email,code:'000123',password:'test-only!',
  }});
});

it('切换请求不确定时禁止发送，刷新后按服务器返回来源创建任务', async () => {
  store.setState({services});
  await store.getState().refreshServices(() => veyloApi.changeSource('platform'));
  await store.getState().sendChatMessage('不应发起');
  expect(calls.map(c=>c.path)).toEqual(['/services/source']);
  await store.getState().refreshServices();
  await store.getState().sendChatMessage('已确认');
  expect(calls.at(-1)).toMatchObject({path:'/runs',body:{source:'personal'}});
});

it('旧账号的服务设置迟到不得覆盖新会话或带入密钥', async () => {
  let finish!: (value: typeof services) => void;
  vi.spyOn(veyloApi,'services').mockImplementation(()=>new Promise(resolve=>{finish=resolve;}));
  const pending = store.getState().refreshServices();
  store.getState().logout();
  store.setState({user:{...user,id:'other',source:'platform'}});
  finish(services);
  await pending;
  expect(store.getState().services).toBeNull();
  expect(store.getState().user?.source).toBe('platform');
});

it('账户越权时即使强制进入后台也不加载管理数据', async () => {
  const { App } = await import('../../App');
  store.setState({activeTab:'admin',authLoading:false,bootstrapSession:vi.fn()});
  render(<App />);
  expect(screen.queryByText('运营管理')).toBeNull();
  expect(calls).toEqual([]);
});

it('后台兑换码仅当次展示，不写入持久化或全局状态', async () => {
  await openAdmin();
  responses['/admin/codes'] = {batch:'sample',codes:['one-time-only']};
  fireEvent.click(screen.getByText('兑换码'));
  fill('面额（积分）','0.000001');
  fill('数量','1');
  fill('有效天数','2');
  fireEvent.click(screen.getByText('生成兑换码'));
  await screen.findByDisplayValue('one-time-only');
  expect(calls.find(c=>c.path==='/admin/codes')?.body).toEqual({amount:0.000001,count:1,days:2});
  expect(reasonFor('/admin/codes')).toBe(encodeURIComponent('调试 / 原因'));
  expect(JSON.stringify(store.getState())).not.toContain('one-time-only');
  expect(JSON.stringify(localStorage)).not.toContain('one-time-only');
  fireEvent.click(screen.getByText('已保存，隐藏兑换码'));
  expect(screen.queryByDisplayValue('one-time-only')).toBeNull();
});

it('核对未知用量时没有证据要明确填双零和原因', async () => {
  await openAdmin({reviews:[{id:'r',model:'one',user_id:'a',amount:2,created_at:'2026-01-01'}]});
  fireEvent.click(screen.getByText('待核对 (1)'));
  fireEvent.click(screen.getByText('确认核对'));
  expect(calls.some(c=>c.path.includes('/reviews/'))).toBe(false);
  fill('输入 Token','0');
  fill('输出 Token','0');
  fill('核对说明','超时缺少证据');
  fireEvent.click(screen.getByText('确认核对'));
  await waitFor(()=>expect(calls.at(-1)).toMatchObject({
    path:'/admin/reviews/r',body:{input_tokens:0,output_tokens:0,reason:'超时缺少证据'}
  }));
});

function reasonFor(path: string) {
  const call = vi.mocked(fetch).mock.calls.find(([url])=>String(url).endsWith(path));
  return new Headers(call?.[1]?.headers).get('X-Reason');
}

it('管理员删除 SMTP 密码和作废兑换码需要有效原因，拒绝空白或过长原因', async () => {
  await openAdmin({keys:['smtp'],codes:[{id:'c',amount:20,batch:'b',expires_at:'2028-01-01',state:'available',redeemed_by:null}]});
  vi.mocked(window.prompt).mockReturnValueOnce(' ').mockReturnValueOnce('a'.repeat(201));
  fireEvent.click(screen.getByText('平台密钥'));
  const remove = screen.getByLabelText('删除平台 SMTP 密码');
  fireEvent.click(remove);
  fireEvent.click(remove);
  expect(calls.some(c=>c.path.includes('/keys/smtp'))).toBe(false);
  expect(screen.getByText(/恢复部署默认密码/)).toBeTruthy();
  fireEvent.click(remove);
  // Never echo a raw provider response for a secret-management request.
  await screen.findByText('请求失败 (400)');
  expect(screen.queryByText('拒绝请求')).toBeNull();
  expect(reasonFor('/admin/keys/smtp')).toBe(encodeURIComponent('调试 / 原因'));
  fireEvent.click(screen.getByText('兑换码'));
  fireEvent.click(screen.getByText('作废'));
  await waitFor(()=>expect(reasonFor('/admin/codes/c/revoke')).toBe(encodeURIComponent('调试 / 原因')));
});

it('定时任务失败显示摘要并刷新积分，不提示完成', async () => {
  responses['/automations/demo/trigger'] = {status:'failed',summary:'个人密钥已失效',is_duplicate:false};
  responses['/assets'] = [];
  responses['/me'] = {...user,credits:15};
  await store.getState().triggerAutomationNow('demo');
  expect(store.getState().errorMessage).toContain('个人密钥已失效');
  expect(store.getState().toastMessage).toBeNull();
  expect(store.getState().user?.credits).toBe(15);
});

it('旧定时任务的余额和流水迟到时，不覆盖兑换后的最新状态', async () => {
  let finish!: (value: typeof user) => void;
  vi.spyOn(veyloApi,'getMe').mockImplementationOnce(()=>new Promise(resolve=>{finish=resolve;}));
  responses['/automations/demo/trigger'] = {status:'completed',summary:'完成',is_duplicate:false};
  responses['/assets'] = [];
  const pending = store.getState().triggerAutomationNow('demo');
  await waitFor(()=>expect(finish).toBeDefined());
  responses['/me'] = {...user,credits:80};
  responses['/credits/ledger'] = [{id:'new'}];
  await store.getState().refreshBalance();
  finish(user);
  await pending;
  expect(store.getState().user?.credits).toBe(80);
  expect(store.getState().creditLedger).toEqual([{id:'new'}]);
});

it('其他标签切换账号时清除本页会话及数据，保留新账号令牌', async () => {
  const {App} = await import('../../App');
  veyloApi.setToken('first-sample');
  store.setState({authLoading:false,services,bootstrapSession:vi.fn()});
  render(<App/>);
  localStorage.setItem('veylo_access_token','second-sample');
  fireEvent(window,new StorageEvent('storage',{key:'veylo_access_token',newValue:'second-sample',storageArea:localStorage}));
  await screen.findByText('登录 Veylo');
  expect(veyloApi.getToken()).toBeNull();
  expect(store.getState().services).toBeNull();
  expect(localStorage.getItem('veylo_access_token')).toBe('second-sample');
});

it('下载完成前其他标签切换令牌，即便 storage 事件尚未送达也拒绝旧文件', async () => {
  veyloApi.setToken('first-sample');
  responses['/assets/versions/v/download'] = {};
  const download = veyloApi.downloadAssetBlob('v');
  localStorage.setItem('veylo_access_token','second-sample');
  await expect(download).rejects.toThrow('登录状态已变更');
  veyloApi.logout();
  expect(localStorage.getItem('veylo_access_token')).toBe('second-sample');
});

it('对话和生图的私有资料授权按任务原来源提示后续费用', async () => {
  const { ChatWorkspace } = await import('../chat/ChatWorkspace');
  const { ImageStudioWorkspace } = await import('../image-studio/ImageStudioWorkspace');
  const run = {
    id:'task',conversation_id:'one',goal:'测试',status:'waiting_approval' as const,source:'platform' as const,
    model_preference:'auto',resolved_model:null,final_output:null,error_message:null,last_seq:0,memory_polluted:false,
    tool_calls:[],events:[],approvals:[{id:'p',approval_type:'private_data_outbound' as const,tool_name:'test',tool_call_id:null,
      receiver:'test',estimated_credits:0,involved_assets:[],status:'pending' as const,reason:'授权'}]
  };
  store.setState({activeRun:run,imageStudioRun:{...run,source:'personal'}});
  render(<><ChatWorkspace/><ImageStudioWorkspace/></>);
  expect(screen.getByText(/模型按实际用量扣除平台积分/)).toBeTruthy();
  expect(screen.getByText(/使用个人密钥，平台资源另计/)).toBeTruthy();
  expect(screen.queryByText(/0 积分/)).toBeNull();
});
