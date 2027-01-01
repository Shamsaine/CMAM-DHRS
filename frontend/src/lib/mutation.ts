// One save at a time. TanStack Query's isPending only changes on the next render, so two taps
// that arrive before it (a double tap, or Enter pressed twice) would both send the request and
// save the record twice. This wrapper keeps the in-flight state in a ref, which changes at once:
// a second mutate() while the first is still being sent is ignored. Use it for every save.
import {
  useMutation as useTanstackMutation,
  type DefaultError,
  type MutateOptions,
  type UseMutateFunction,
  type UseMutationOptions,
  type UseMutationResult,
} from "@tanstack/react-query";
import { useCallback, useRef } from "react";

export function useMutation<TData = unknown, TError = DefaultError, TVariables = void, TContext = unknown>(
  options: UseMutationOptions<TData, TError, TVariables, TContext>,
): UseMutationResult<TData, TError, TVariables, TContext> {
  const result = useTanstackMutation(options);
  const sendingRef = useRef(false);
  const { mutate: send } = result;
  const mutate: UseMutateFunction<TData, TError, TVariables, TContext> = useCallback(
    (...args: Parameters<UseMutateFunction<TData, TError, TVariables, TContext>>) => {
      if (sendingRef.current) return;
      sendingRef.current = true;
      const [variables, callOptions] = args as [TVariables, MutateOptions<TData, TError, TVariables, TContext>?];
      const sendOnce = send as (variables: TVariables, options?: MutateOptions<TData, TError, TVariables, TContext>) => void;
      sendOnce(variables, {
        ...callOptions,
        onSettled: (...settled) => {
          sendingRef.current = false;
          callOptions?.onSettled?.(...settled);
        },
      });
    },
    [send],
  );
  return { ...result, mutate };
}
