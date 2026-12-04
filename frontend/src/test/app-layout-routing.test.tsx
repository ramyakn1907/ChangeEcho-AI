import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../app/router/AppRouter';

describe('App layout, routing, sidebar, and accessibility', () => {
  beforeEach(() => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          status: 'ok',
          service: 'changeecho-ai',
          environment: 'test',
          database: 'connected',
          llm_provider: 'mock',
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    );
  });

  it('renders application, supports sidebar navigation and active route highlighting', async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/']}>
        <AppRoutes backendLabel="Backend Connected" backendVariant="success" />
      </MemoryRouter>,
    );

    const overviewLink = screen.getByRole('link', { name: 'Overview' });
    expect(overviewLink).toHaveAttribute('aria-current', 'page');

    const analyticsLink = screen.getByRole('link', { name: 'Execution Analytics' });
    await user.click(analyticsLink);

    expect(analyticsLink).toHaveAttribute('aria-current', 'page');
    expect(screen.getByTestId('header-breadcrumb')).toHaveTextContent('Execution Analytics');
  });

  it('supports collapsing desktop sidebar and opening mobile navigation', async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/']}>
        <AppRoutes />
      </MemoryRouter>,
    );

    const sidebar = screen.getByLabelText('Desktop sidebar');
    expect(sidebar).toHaveAttribute('data-collapsed', 'false');

    const collapseBtn = screen.getByRole('button', { name: 'Collapse sidebar' });
    await user.click(collapseBtn);
    expect(sidebar).toHaveAttribute('data-collapsed', 'true');
    expect(screen.getByRole('button', { name: 'Expand sidebar' })).toBeInTheDocument();

    const mobileOpenBtn = screen.getByRole('button', { name: 'Open mobile navigation' });
    await user.click(mobileOpenBtn);
    expect(screen.getByLabelText('Mobile navigation')).toBeInTheDocument();

    const mobileCloseBtn = screen.getByRole('button', { name: 'Close mobile navigation' });
    await user.click(mobileCloseBtn);
    expect(screen.queryByLabelText('Mobile navigation')).not.toBeInTheDocument();
  });

  it('renders NotFoundPage for unknown routes and provides accessible header buttons', () => {
    render(
      <MemoryRouter initialEntries={['/non-existent-route']}>
        <AppRoutes />
      </MemoryRouter>,
    );

    expect(screen.getByText('404 — Route not found')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Notifications' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'User menu' })).toBeInTheDocument();
  });
});
