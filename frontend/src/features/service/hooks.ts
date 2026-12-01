import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useToast } from '@astryxdesign/core/Toast'
import { ApiError, get, post } from '../../services/api'
import type { Deployment, Service } from '../../types/api'
import { IN_PROGRESS } from '../../components/Status'

export function useService(id: string) {
  return useQuery({
    queryKey: ['service', id],
    queryFn: () => get<Service>(`/api/services/${id}`),
    refetchInterval: (q) => (q.state.data?.status === 'deploying' ? 3000 : 15000),
  })
}

export function useDeploys(serviceId: string) {
  return useQuery({
    queryKey: ['deploys', serviceId],
    queryFn: () => get<Deployment[]>(`/api/services/${serviceId}/deploys?limit=50`),
    refetchInterval: (q) => (q.state.data?.some((d) => IN_PROGRESS.includes(d.status)) ? 2500 : 15000),
  })
}

/** POST an action and refresh service + deployment queries; reports errors as toasts. */
export function useServiceAction(serviceId: string) {
  const qc = useQueryClient()
  const toast = useToast()
  return useMutation({
    mutationFn: ({ path }: { path: string; success: string }) => post<unknown>(path),
    onSuccess: (_d, vars) => {
      toast({ body: vars.success, type: 'info' })
    },
    onError: (e) => {
      toast({ body: e instanceof ApiError ? e.message : 'Action failed', type: 'error' })
    },
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ['service', serviceId] })
      void qc.invalidateQueries({ queryKey: ['deploys', serviceId] })
      void qc.invalidateQueries({ queryKey: ['overview'] })
    },
  })
}
