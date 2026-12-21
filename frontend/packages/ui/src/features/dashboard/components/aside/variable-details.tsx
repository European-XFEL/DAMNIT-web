import type { ReactNode } from 'react'
import { ScrollArea } from '@mantine/core'

import SectionHeading from '#src/components/headings/section-heading'
import type { Variable } from '#src/data/table/table-data.types'

import classes from './variable-details.module.css'
import { DataText, MonoValue } from './detail-text'

type FieldProps = {
  title: string
  children: ReactNode
}

function Field({ title, children }: FieldProps) {
  return (
    <div className={classes.field}>
      <dt>
        <SectionHeading>{title}</SectionHeading>
      </dt>
      <dd className={classes.value}>{children}</dd>
    </div>
  )
}

type VariableDetailsProps = {
  variable: Variable
}

function VariableDetails({ variable }: VariableDetailsProps) {
  const { name, tags, description } = variable

  return (
    <ScrollArea h="100%" offsetScrollbars>
      <dl className={classes.fields}>
        <Field title="Name">
          <MonoValue>{name}</MonoValue>
        </Field>
        <Field title="Tags">
          {tags.length > 0 ? (
            <DataText>{tags.join(', ')}</DataText>
          ) : (
            <DataText muted>No tags</DataText>
          )}
        </Field>
        <Field title="Description">
          {description ? (
            <DataText className={classes.description}>{description}</DataText>
          ) : (
            <DataText muted>No description</DataText>
          )}
        </Field>
      </dl>
    </ScrollArea>
  )
}

export default VariableDetails
