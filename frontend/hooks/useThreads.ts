import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { fetchThreads, createThread, deleteThread } from "@/lib/chatApi";

export function useThreads() {
  return useQuery({
    queryKey: ["threads"],
    queryFn: fetchThreads,
    staleTime: 30_000,
  });
}

export function useCreateThread() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: createThread,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["threads"] }),
  });
}

export function useDeleteThread() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: deleteThread,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["threads"] }),
  });
}
