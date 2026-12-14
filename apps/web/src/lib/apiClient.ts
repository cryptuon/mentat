/**
 * Shared Axios instance for the Mentat backend API.
 *
 * - Base URL, timeout and headers come from `API_CONFIG` (`VITE_API_URL`).
 * - Attaches the JWT stored by the auth store (`localStorage.auth_token`).
 * - On 401, clears the stored session so the UI falls back to signed-out state.
 *
 * This file was referenced by the auth store, API services and Curator Console
 * but had never been committed (the root .gitignore excluded every `lib/`
 * directory), so the web app could not build from a clean checkout.
 */
import axios, { AxiosError, type InternalAxiosRequestConfig } from 'axios';
import { API_CONFIG } from '@/config/api';

export const AUTH_TOKEN_KEY = 'auth_token';
export const AUTH_USER_KEY = 'user';

const apiClient = axios.create({
  baseURL: API_CONFIG.baseURL,
  timeout: API_CONFIG.timeout,
  headers: API_CONFIG.headers,
});

apiClient.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  const token = localStorage.getItem(AUTH_TOKEN_KEY);
  if (token) {
    config.headers.set('Authorization', `Bearer ${token}`);
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    if (error.response?.status === 401) {
      localStorage.removeItem(AUTH_TOKEN_KEY);
      localStorage.removeItem(AUTH_USER_KEY);
    }
    return Promise.reject(error);
  }
);

export default apiClient;
