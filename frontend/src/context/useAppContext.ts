import { useContext } from 'react'
import { AppContext } from './app-context'

export function useAppContext() {
  const value = useContext(AppContext)
  if (!value) throw new Error('useAppContext must be used within AppProvider.')
  return value
}
