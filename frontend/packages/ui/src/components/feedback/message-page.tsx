import type { ReactNode } from 'react'
import { Container, Title } from '@mantine/core'

import styles from './message-page.module.css'

type MessagePageProps = {
  title: ReactNode
  children: ReactNode
}

function MessagePage({ title, children }: MessagePageProps) {
  return (
    <Container mt="xl" size="md" className={styles.root}>
      <div className={styles.body}>
        <Title order={1} size="h2">
          {title}
        </Title>
        <div className={styles.controls}>{children}</div>
      </div>
    </Container>
  )
}

export default MessagePage
