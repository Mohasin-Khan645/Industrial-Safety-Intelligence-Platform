import tseslint from 'typescript-eslint'

export default tseslint.config(
  { ignores: ['dist/**', 'node_modules/**', '.github/**', 'backend/.venv/**', 'backend/htmlcov/**'] },
  ...tseslint.configs.recommended,
)
