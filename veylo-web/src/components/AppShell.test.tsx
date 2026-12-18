import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { useVeyloStore } from '../store/useVeyloStore';
import { ChatWorkspace } from '../features/chat/ChatWorkspace';
import { VideoStudioWorkspace } from '../features/video-studio/VideoStudioWorkspace';
import { AppShell } from './AppShell';

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn(() => { throw new Error('Unexpected network request'); }));
  useVeyloStore.setState({
    conversations: [{ id: 'one', title: '测试对话', updated_at: '', private_data_approved: false }],
    selectConversation: vi.fn(),
    deleteConversation: vi.fn(),
  });
});

afterEach(() => {
  cleanup();
  expect(fetch).not.toHaveBeenCalled();
  vi.unstubAllGlobals();
  useVeyloStore.setState(useVeyloStore.getInitialState(), true);
});

it('主导航整合历史，收起和展开不清空输入内容', () => {
  render(<AppShell><ChatWorkspace /></AppShell>);
  const sidebar = within(screen.getByLabelText('主导航'));
  const input = screen.getByRole('textbox');
  fireEvent.change(input, { target: { value: '草稿' } });
  expect(sidebar.getByText('测试对话')).toBeTruthy();
  fireEvent.click(sidebar.getByLabelText('收起侧边栏'));
  expect(sidebar.queryByText('测试对话')).toBeNull();
  fireEvent.click(sidebar.getByLabelText('展开侧边栏'));
  expect(screen.getByDisplayValue('草稿')).toBe(input);
  fireEvent.click(sidebar.getByText('测试对话'));
  expect(useVeyloStore.getState().selectConversation).toHaveBeenCalledWith('one');
  expect(useVeyloStore.getState().deleteConversation).not.toHaveBeenCalled();
});

it('窄屏历史返回时保留草稿，新对话仍会清空', () => {
  vi.stubGlobal('innerWidth', 390);
  render(<ChatWorkspace />);
  fireEvent.change(screen.getByRole('textbox'), { target: { value: '草稿' } });
  fireEvent.click(screen.getByText('历史'));
  expect(screen.getByText('测试对话')).toBeTruthy();
  fireEvent.click(screen.getByText('返回'));
  expect(screen.getByDisplayValue('草稿')).toBeTruthy();
  fireEvent.click(screen.getByText('新对话'));
  expect(screen.queryByDisplayValue('草稿')).toBeNull();
});

it('分镜轨道随添加和时长编辑更新', () => {
  render(<VideoStudioWorkspace />);
  const track = screen.getByRole('list', { name: '分镜时间轴' });
  const count = track.children.length;
  fireEvent.click(screen.getByText('添加分镜'));
  expect(track.children).toHaveLength(count + 1);
  fireEvent.change(screen.getAllByRole('spinbutton')[0], { target: { value: '7' } });
  expect(track.firstElementChild?.textContent).toContain('7 秒');
});

it('打开手机历史后切换到桌面会恢复对话草稿', () => {
  vi.stubGlobal('innerWidth', 960);
  render(<AppShell><ChatWorkspace /></AppShell>);
  fireEvent.change(screen.getByRole('textbox'), { target: { value: '跨断点草稿' } });
  fireEvent.click(screen.getByText('历史'));
  expect(screen.queryByRole('textbox')).toBeNull();
  vi.stubGlobal('innerWidth', 1024);
  fireEvent.resize(window);
  expect(screen.getByDisplayValue('跨断点草稿')).toBeTruthy();
});
