import { api, clearToken, setToken } from '../api.js';
import { h } from '../dom.js';

export function mount(root, { navigate }) {
  const error = h('p', { class: 'error', role: 'alert' });
  const input = h('input', {
    type: 'password',
    placeholder: 'API token',
    autocomplete: 'current-password',
    required: true,
  });
  const form = h(
    'form',
    {
      class: 'card',
      onsubmit: async (event) => {
        event.preventDefault();
        setToken(input.value.trim());
        try {
          await api.listSongs();
          navigate('/');
        } catch (e) {
          clearToken();
          error.textContent = e.status === 401 ? 'Wrong token' : e.message;
        }
      },
    },
    h('h1', { text: 'chordbook' }),
    h('p', { class: 'muted', text: 'Enter the token from API_TOKEN.' }),
    input,
    error,
    h('button', { class: 'primary', type: 'submit', text: 'Sign in' }),
  );
  root.append(h('main', { class: 'center' }, form));
  input.focus();
}
