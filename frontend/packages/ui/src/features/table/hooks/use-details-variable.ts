import type { Variable } from '#src/data/table/table-data.types'
import { useTableMeta } from '#src/data/table/use-table-meta'
import { useAppSelector } from '#src/app/store/hooks'
import { selectDetailsVariable } from '#src/features/table/stores/table.selectors'

// As in useSelectedRun, a name the metadata no longer lists reads as nothing
// open.
export function useDetailsVariable(): Variable | undefined {
  const name = useAppSelector(selectDetailsVariable)
  const { variables } = useTableMeta()

  return name != null && Object.hasOwn(variables, name)
    ? variables[name]
    : undefined
}
