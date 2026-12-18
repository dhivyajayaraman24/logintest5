import proxyRoutes from '../viteProxy.config.cjs';

test('Vite keeps backend-owned routes on the same preview origin', () => {
  /**
   * feature_id/run_id: 4ab00993751a48aea3d12ff7e731b0d5
   * task_id: TASK-001
   * acceptance: AC-001
   * verifies: /api health traffic and /home are proxied to FastAPI.
   */
  expect(proxyRoutes['/api'].target).toBe('http://127.0.0.1:8000');
  expect(proxyRoutes['/home'].target).toBe('http://127.0.0.1:8000');
});
