import { useNavigate } from 'react-router'

import MainNavButton from '#src/components/buttons/main-nav-button'
import MessagePage from '#src/components/feedback/message-page'

type NotFoundPageProps = { homeTo?: string }

function NotFoundPage({ homeTo = '/home' }: NotFoundPageProps) {
  const navigate = useNavigate()

  return (
    <MessagePage title="DAMNIT! Page not found.">
      <MainNavButton variant="filled" onClick={() => navigate(homeTo)}>
        Return home
      </MainNavButton>
    </MessagePage>
  )
}

export default NotFoundPage
