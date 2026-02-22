import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  fetchThreads,
  fetchMessages,
  createThread,
  deleteThread,
  renameThread,
} from '@/lib/chatApi'

export function useThreads() {
  return useQuery({
    queryKey: ['threads'],
    queryFn: fetchThreads,
    staleTime: 30_000,
  })
}

export function useThreadMessages(threadId: string | null) {
  return useQuery({
    queryKey: ['thread-messages', threadId],
    queryFn: () => fetchMessages(threadId!),
    enabled: !!threadId,
    staleTime: 0,
  })
}

export function useCreateThread() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: createThread,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['threads'] }),
  })
}

export function useDeleteThread() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: deleteThread,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['threads'] }),
  })
}

export function useRenameThread() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ threadId, title }: { threadId: string; title: string }) =>
      renameThread(threadId, title),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['threads'] }),
  })
}
