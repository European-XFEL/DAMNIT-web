import MainNavButton from '#src/components/buttons/main-nav-button'
import MessagePage from '#src/components/feedback/message-page'

// logRouteError, each app's RouterProvider onError, logs the error to the
// console, so the page shows no message.
function ErrorPage() {
  return (
    <MessagePage title="DAMNIT! Something went wrong.">
      <MainNavButton variant="filled" onClick={() => window.location.reload()}>
        Reload
      </MainNavButton>
    </MessagePage>
  )
}

export default ErrorPage
