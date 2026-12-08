export default [{
  files: ['dashboard/**/*.js'],
  languageOptions: {
    ecmaVersion: 2022,
    globals: {
      document: 'readonly', window: 'readonly', location: 'readonly',
      URLSearchParams: 'readonly', setInterval: 'readonly'
    }
  },
  rules: {
    'no-undef': 'error',
    'no-unused-vars': ['error', {args: 'none', caughtErrors: 'none'}],
    'no-unreachable': 'error',
    'no-dupe-keys': 'error',
    'eqeqeq': ['error', 'smart']
  }
}];
