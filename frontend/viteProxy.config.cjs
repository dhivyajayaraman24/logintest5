const backendOrigin = process.env.VITE_BACKEND_ORIGIN ?? 'http://127.0.0.1:8000';

module.exports = {
  '/api': {
    target: backendOrigin,
    changeOrigin: true,
  },
  '/home': {
    target: backendOrigin,
    changeOrigin: true,
  },
};
